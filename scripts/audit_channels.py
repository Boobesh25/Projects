import psycopg2
import os

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:MySecretPassword123@127.0.0.1:5432/career_portal")

def audit():
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()
    
    cur.execute("SELECT count(*) FROM company_jobs;")
    total = cur.fetchone()[0]
    print(f"Total jobs in DB: {total}")
    
    cur.execute("SELECT source_channel, count(*) FROM company_jobs GROUP BY source_channel ORDER BY count(*) DESC;")
    sources = cur.fetchall()
    print("\n=== BREAKDOWN BY SOURCE CHANNEL ===")
    for s, c in sources:
        print(f"{s}: {c}")
        
    print("\n=== SAMPLE 'Career Page (Universal)' (15 records) ===")
    cur.execute("SELECT company_name, title, location, raw_description FROM company_jobs WHERE source_channel = 'Career Page (Universal)' LIMIT 15;")
    univ = cur.fetchall()
    for row in univ:
        print(f"Company: {row[0]} | Title: {row[1]} | Loc: {row[2]}")
        desc_snippet = (row[3] or '')[:120].strip()
        print(f"Desc snippet: {desc_snippet}...\n")
        
    print("\n=== SAMPLE 'Career Page (Schema.org)' (10 records) ===")
    cur.execute("SELECT company_name, title, location, experience_text, skills_required FROM company_jobs WHERE source_channel = 'Career Page (Schema.org)' LIMIT 10;")
    schema_jobs = cur.fetchall()
    for row in schema_jobs:
        print(f"Company: {row[0]} | Title: {row[1]} | Loc: {row[2]} | Exp: {row[3]}")
        print(f"Skills: {row[4][:60] if row[4] else ''}\n")
        
    print("\n=== SUSPICIOUS URL PATTERNS ===")
    cur.execute("""
        SELECT count(*) FROM company_jobs 
        WHERE url ILIKE '%/service/%' 
           OR url ILIKE '%/product/%' 
           OR url ILIKE '%/solutions/%'
           OR url ILIKE '%/case-studies/%'
           OR url ILIKE '%/blog/%'
           OR url ILIKE '%/news/%';
    """)
    suspicious_count = cur.fetchone()[0]
    print(f"Suspicious URL count: {suspicious_count}")
    
    if suspicious_count > 0:
        cur.execute("""
            SELECT id, company_name, title, url, source_channel FROM company_jobs 
            WHERE url ILIKE '%/service/%' 
               OR url ILIKE '%/product/%' 
               OR url ILIKE '%/solutions/%'
               OR url ILIKE '%/case-studies/%'
               OR url ILIKE '%/blog/%'
               OR url ILIKE '%/news/%'
            LIMIT 10;
        """)
        for r in cur.fetchall():
            print(f"- [{r[4]}] {r[1]} | {r[2]} | {r[3]}")

    cur.close()
    conn.close()

if __name__ == "__main__":
    audit()
