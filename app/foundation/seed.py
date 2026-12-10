"""Idempotent synthetic seed. Run only on a migrated local lab database."""
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.foundation import schema_v1 as s
from app.foundation.database import FoundationDatabase

DAY_ZONE = ZoneInfo("Asia/Dhaka")


def seed(db):
    today = datetime.now(DAY_ZONE).date()
    for number, tenant in enumerate(("demo-a", "demo-b"), 1):
        with db.transaction(tenant) as c:
            if c.scalar(select(s.hospitals.c.id).where(s.hospitals.c.id == tenant)):
                continue
            title = f"ডেমো হাসপাতাল {tenant[-1].upper()}"
            c.execute(s.hospitals.insert().values(
                id=tenant, name=title, greeting=f"স্বাগতম। এটি {title} এর পরীক্ষামূলক AI সহকারী। শুধু কাল্পনিক তথ্য দিন।",
                emergency="জরুরি হলে নিকটস্থ জরুরি বিভাগে যান।",
            ))
            c.execute(s.lines.insert().values(hospital_id=tenant, id=f"line-{tenant}", number=f"lab-{number}"))
            for idx, role in enumerate(("hospital-admin", "front-desk"), 1):
                subject = f"00000000-0000-4000-8000-{number * 10 + idx:012d}"
                c.execute(s.users.insert().values(
                    hospital_id=tenant, id=subject, subject=subject, name=f"Synthetic {role}",
                    email=f"{tenant}-{idx}@example.test", role=role,
                ))
            for index, name, dept, fee in (
                (1, "ডা. নমুনা রহমান", "মেডিসিন", 500),
                (2, "ডা. নমুনা দাস", "চক্ষু", 700),
            ):
                c.execute(s.departments.insert().values(hospital_id=tenant, id=f"dept-{index}", name_bn=dept))
                c.execute(s.doctors.insert().values(
                    hospital_id=tenant, id=f"d{index}", name=name, department_id=f"dept-{index}",
                    fee=fee, serial_limit=10,
                ))
                for offset in (1, 2):
                    c.execute(s.sessions.insert().values(
                        hospital_id=tenant, id=f"d{index}-{offset}", doctor_id=f"d{index}",
                        date=(today + timedelta(days=offset)).isoformat(), arrival="10:00", capacity=10,
                    ))


if __name__ == "__main__":
    db = FoundationDatabase(os.environ["DATABASE_URL"])
    db.verify_runtime_role()
    seed(db)
    db.engine.dispose()
