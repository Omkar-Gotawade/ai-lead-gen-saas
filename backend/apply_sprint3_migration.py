import os
from sqlalchemy import create_engine, text

def run_migration():
    # Use localhost to connect to postgres exposed port
    db_url = "postgresql://postgres:postgres@localhost:5432/leadgen_db"
    engine = create_engine(db_url)
    
    with engine.connect() as conn:
        print("Adding Sprint 3 fields to contact_emails...")
        try:
            conn.execute(text("ALTER TABLE contact_emails ADD COLUMN verification_reason VARCHAR(1000);"))
        except Exception as e:
            print(f"Error: {e}")
        try:
            conn.execute(text("ALTER TABLE contact_emails ADD COLUMN normalized_email VARCHAR(255);"))
        except Exception as e:
            print(f"Error: {e}")
        try:
            conn.execute(text("ALTER TABLE contact_emails ADD COLUMN syntax_valid BOOLEAN;"))
        except Exception as e:
            print(f"Error: {e}")
        try:
            conn.execute(text("ALTER TABLE contact_emails ADD COLUMN hunter_used BOOLEAN NOT NULL DEFAULT FALSE;"))
        except Exception as e:
            print(f"Error: {e}")
        try:
            conn.execute(text("ALTER TABLE contact_emails ADD COLUMN hunter_credit_used BOOLEAN NOT NULL DEFAULT FALSE;"))
        except Exception as e:
            print(f"Error: {e}")
        try:
            conn.execute(text("ALTER TABLE contact_emails ADD COLUMN hunter_checked_at TIMESTAMP WITHOUT TIME ZONE;"))
        except Exception as e:
            print(f"Error: {e}")

        print("Adding Sprint 3 fields to leads...")
        try:
            conn.execute(text("ALTER TABLE leads ADD COLUMN confidence_reasons JSONB;"))
        except Exception as e:
            print(f"Error: {e}")
        try:
            conn.execute(text("ALTER TABLE leads ADD COLUMN send_eligibility VARCHAR(50);"))
        except Exception as e:
            print(f"Error: {e}")
        try:
            conn.execute(text("ALTER TABLE leads ADD COLUMN eligibility_reason VARCHAR(1000);"))
        except Exception as e:
            print(f"Error: {e}")
            
        conn.commit()
        print("Done!")

if __name__ == "__main__":
    run_migration()
