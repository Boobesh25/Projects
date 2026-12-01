import psycopg2
import os

DB_URL = os.environ.get("DATABASE_URL", "postgresql://postgres:MySecretPassword123@127.0.0.1:5432/career_portal")

def purge():
    conn = psycopg2.connect(DB_URL)
    cur = conn.cursor()
    cur.execute("""
        DELETE FROM company_jobs 
        WHERE url ILIKE '%/service/%' 
           OR url ILIKE '%/solutions/%'
           OR url ILIKE '%/case-studies/%'
           OR url ILIKE '%/product/%'
           OR url ILIKE '%/blog/%'
           OR url ILIKE '%/news/%';
    """)
    deleted = cur.rowcount
    conn.commit()
    print(f"Purged {deleted} marketing/service records.")
    
    cur.execute("SELECT count(*) FROM company_jobs;")
    total = cur.fetchone()[0]
    print(f"Remaining pristine jobs in DB: {total}")
    cur.close()
    conn.close()

if __name__ == "__main__":
    purge()
