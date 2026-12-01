import os
import sys
import re
import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
import psycopg2

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scripts.cloud_sync_worker import (
    extract_authentic_job_details,
    clean_html_fragment,
    cap_description,
    segregate_skills,
    parse_exp_strict,
    format_exp_text,
)

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:MySecretPassword123@127.0.0.1:5432/career_portal")


def has_nav_junk(text):
    if not text:
        return True
    low = text.lower()
    return any(p in low for p in [
        "[![", "explore platform", "[skip to", "[back to", "toggle menu",
        "###### capabilities", "cookie preferences", "themeoptions"
    ])


def repair_database():
    start = time.time()
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()

    # -------------------------------------------------------------------------
    # PASS 1: Re-extract or purge polluted Crawl4AI / Nav-menu records
    # -------------------------------------------------------------------------
    cur.execute("""
        SELECT id, company_name, title, url, source_channel, raw_description
        FROM company_jobs
        WHERE source_channel = 'Career Page (Crawl4AI)'
           OR raw_description ILIKE '%[![%'
           OR raw_description ILIKE '%Explore Platform%'
           OR raw_description ILIKE '%[Skip to%'
           OR raw_description ILIKE '%[Back to%'
           OR raw_description ILIKE '%toggle menu%';
    """)
    polluted_rows = cur.fetchall()
    print(f"[PASS 1] Found {len(polluted_rows)} Crawl4AI / Nav-polluted rows to re-extract or purge...")

    def _reextract(row):
        row_id, comp, old_title, url, ch, old_desc = row
        try:
            res = extract_authentic_job_details(url, comp)
            return row_id, url, res
        except Exception:
            return row_id, url, None

    cur.execute("SELECT to_regclass('public.analysis_job_results') IS NOT NULL;")
    has_analysis_table = bool(cur.fetchone()[0])

    p1_updated = 0
    p1_deleted = 0
    with ThreadPoolExecutor(max_workers=12) as ex:
        futures = [ex.submit(_reextract, r) for r in polluted_rows]
        for fut in as_completed(futures):
            row_id, url, res = fut.result()
            if res and not has_nav_junk(res.get("raw_description", "")):
                cur.execute("""
                    UPDATE company_jobs
                    SET title = %s,
                        location = %s,
                        work_mode = %s,
                        min_exp = %s,
                        max_exp = %s,
                        experience_text = %s,
                        skills_required = %s,
                        must_have_skills = %s,
                        nice_to_have_skills = %s,
                        raw_description = %s,
                        source_channel = %s
                    WHERE id = %s;
                """, (
                    res["title"],
                    res["location"],
                    res["work_mode"],
                    res["min_exp"],
                    res["max_exp"],
                    res["experience_text"],
                    json.dumps(res["skills"]),
                    json.dumps(res["must_have_skills"]),
                    json.dumps(res["nice_to_have_skills"]),
                    cap_description(res["raw_description"], 15000),
                    res["source_channel"],
                    row_id,
                ))
                p1_updated += 1
            else:
                if has_analysis_table:
                    cur.execute("DELETE FROM analysis_job_results WHERE job_id = %s;", (row_id,))
                cur.execute("DELETE FROM company_jobs WHERE id = %s;", (row_id,))
                p1_deleted += 1
            if (p1_updated + p1_deleted) % 25 == 0:
                conn.commit()

    conn.commit()
    print(f"[PASS 1 DONE] Re-extracted cleanly: {p1_updated} | Purged foreign/nav-only: {p1_deleted}")

    # -------------------------------------------------------------------------
    # PASS 2: Re-fetch truncated (>=2490 chars) or HTML-tag polluted portal rows
    # -------------------------------------------------------------------------
    cur.execute("""
        SELECT id, company_name, title, url, source_channel, raw_description
        FROM company_jobs
        WHERE source_channel IN ('Career Page (Schema.org)', 'Career Page (Custom)', 'Career Page (Universal)')
          AND (
              length(raw_description) >= 2490
              OR raw_description ~* '<(p|div|ul|li|span|br|style|strong|b|h[1-6])[>\\s]'
          );
    """)
    portal_rows = cur.fetchall()
    print(f"[PASS 2] Found {len(portal_rows)} truncated/HTML portal rows to refresh & clean...")

    def _refresh_portal(row):
        row_id, comp, old_title, url, ch, old_desc = row
        try:
            res = extract_authentic_job_details(url, comp)
        except Exception:
            res = None
        return row_id, old_title, old_desc, res

    p2_refetched = 0
    p2_cleaned_inplace = 0
    with ThreadPoolExecutor(max_workers=16) as ex:
        futures = [ex.submit(_refresh_portal, r) for r in portal_rows]
        done_cnt = 0
        for fut in as_completed(futures):
            done_cnt += 1
            row_id, old_title, old_desc, res = fut.result()
            if res and len(res.get("raw_description", "")) >= 250 and not has_nav_junk(res["raw_description"]):
                new_desc = cap_description(res["raw_description"], 15000)
                cur.execute("""
                    UPDATE company_jobs
                    SET raw_description = %s,
                        min_exp = COALESCE(%s, min_exp),
                        max_exp = COALESCE(%s, max_exp),
                        experience_text = CASE WHEN %s != 'Not Specified' THEN %s ELSE experience_text END,
                        skills_required = %s,
                        must_have_skills = %s,
                        nice_to_have_skills = %s
                    WHERE id = %s;
                """, (
                    new_desc,
                    res["min_exp"],
                    res["max_exp"],
                    res["experience_text"],
                    res["experience_text"],
                    json.dumps(res["skills"]),
                    json.dumps(res["must_have_skills"]),
                    json.dumps(res["nice_to_have_skills"]),
                    row_id,
                ))
                p2_refetched += 1
            elif old_desc:
                cleaned = cap_description(clean_html_fragment(old_desc), 15000)
                if cleaned != old_desc and len(cleaned) >= 150:
                    cur.execute("UPDATE company_jobs SET raw_description = %s WHERE id = %s;", (cleaned, row_id))
                    p2_cleaned_inplace += 1
            if done_cnt % 250 == 0:
                conn.commit()
                print(f"  -> Progress: {done_cnt}/{len(portal_rows)} | Refetched: {p2_refetched} | Cleaned in-place: {p2_cleaned_inplace}")

    conn.commit()
    print(f"[PASS 2 DONE] Refetched untruncated: {p2_refetched} | Cleaned in-place: {p2_cleaned_inplace}")

    # -------------------------------------------------------------------------
    # PASS 3: Clean any remaining literal HTML tags in ANY remaining row
    # -------------------------------------------------------------------------
    cur.execute("""
        SELECT id, raw_description
        FROM company_jobs
        WHERE raw_description ~* '<(p|div|ul|li|span|br|style|strong|b|h[1-6])[>\\s]';
    """)
    html_remnants = cur.fetchall()
    p3_cleaned = 0
    for r_id, r_desc in html_remnants:
        cleaned = cap_description(clean_html_fragment(r_desc), 15000)
        if cleaned:
            cur.execute("UPDATE company_jobs SET raw_description = %s WHERE id = %s;", (cleaned, r_id))
            p3_cleaned += 1
    conn.commit()
    print(f"[PASS 3 DONE] Cleaned {p3_cleaned} remaining HTML-tag rows in-place.")

    # -------------------------------------------------------------------------
    # FINAL AUDIT REPORT
    # -------------------------------------------------------------------------
    cur.execute("SELECT count(*) FROM company_jobs;")
    final_total = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM company_jobs WHERE raw_description ~* '<(p|div|ul|li|span|br|style|strong|b|h[1-6])[>\\s]';")
    rem_html = cur.fetchone()[0]
    cur.execute("""
        SELECT count(*) FROM company_jobs
        WHERE source_channel = 'Career Page (Crawl4AI)'
           OR raw_description ILIKE '%[![%'
           OR raw_description ILIKE '%Explore Platform%'
           OR raw_description ILIKE '%[Skip to%'
           OR raw_description ILIKE '%toggle menu%';
    """)
    rem_nav = cur.fetchone()[0]
    cur.execute("SELECT count(*) FROM company_jobs WHERE length(raw_description) > 2500;")
    full_len_cnt = cur.fetchone()[0]

    print(f"\n=== POST-REPAIR AUDIT ({int(time.time() - start)}s) ===")
    print(f"Total clean jobs in DB: {final_total}")
    print(f"Remaining rows with literal HTML tags: {rem_html}")
    print(f"Remaining Crawl4AI / Nav-menu rows: {rem_nav}")
    print(f"Jobs storing >2,500 chars untruncated full JDs: {full_len_cnt}")

    cur.execute("""
        SELECT company_name, title, length(raw_description), left(raw_description, 160), right(raw_description, 120)
        FROM company_jobs
        WHERE company_name ILIKE '%Conduent%' OR company_name ILIKE '%Fiserv%' OR company_name ILIKE '%Rapid7%'
        LIMIT 6;
    """)
    print("\n=== VERIFIED SAMPLES (Conduent / Fiserv / Rapid7) ===")
    for r in cur.fetchall():
        print(f"- {r[0]} | {r[1]} | Len: {r[2]}")
        print(f"  Start: {repr(r[3])}")
        print(f"  End:   {repr(r[4])}")

    cur.close()
    conn.close()


if __name__ == "__main__":
    repair_database()
