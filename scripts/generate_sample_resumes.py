"""Write fictional sample resumes for trying candidate search at scale.

Every person is made up (emails use example.com). Cities use real-world spelling
variants ("Poona", "Pune, Maharashtra", "Bengaluru") and experience comes from
dated job histories, so extraction and normalisation get a realistic workout.

Usage:
    python scripts/generate_sample_resumes.py                 # 50 resumes
    python scripts/generate_sample_resumes.py --count 1000 --out synthetic_data/resumes
"""

from __future__ import annotations

import argparse
import random
from pathlib import Path

FIRST = ["Aarav", "Diya", "Kabir", "Isha", "Rohan", "Meera", "Arjun", "Ananya", "Vikram", "Sneha",
         "Aditya", "Priya", "Nikhil", "Pooja", "Siddharth", "Kavya", "Rahul", "Neha", "Varun", "Tanvi"]
LAST = ["Patil", "Kulkarni", "Sharma", "Iyer", "Deshmukh", "Reddy", "Joshi", "Nair", "Gupta",
        "Mehta", "Shah", "Rao", "Banerjee", "Pillai", "Chopra", "Bhosale", "Menon", "Verma"]
CITIES = ["Pune", "Pune, Maharashtra", "Poona", "Mumbai", "Bombay", "Bengaluru", "Bangalore, Karnataka",
          "Hyderabad", "Chennai", "Gurugram", "Delhi", "Kolkata", "Ahmedabad", "Kochi"]
DEGREES = [
    ("B.Tech in Computer Science", ["Python", "Java", "SQL", "AWS", "React.js", "Docker", "Kubernetes", "Node.js"]),
    ("B.E. in Mechanical Engineering", ["AutoCAD", "SolidWorks", "Six Sigma", "ANSYS", "Lean Manufacturing"]),
    ("B.E. in Electronics Engineering", ["Embedded C", "PCB Design", "MATLAB", "IoT", "Verilog"]),
    ("M.Tech in Information Technology", ["Python", "Machine Learning", "TensorFlow", "Spark", "SQL"]),
    ("B.Com", ["Tally", "Excel", "GST", "Accounts Payable", "SAP FICO"]),
    ("MBA in Marketing", ["SEO", "Google Ads", "Brand Strategy", "CRM", "Market Research"]),
    ("M.Sc in Physics", ["Data Analysis", "Python", "MATLAB", "Research"]),
    ("BA in Psychology", ["Recruitment", "Employee Engagement", "HRIS", "Counselling"]),
]
COMPANIES = ["Acme Systems", "Globex Solutions", "Initech", "Umbrella Tech", "Stark Industries India",
             "Wayne Analytics", "Hooli Labs", "Vandelay Exports", "Soylent Foods", "Tyrell Robotics"]
TITLES = ["Engineer", "Senior Engineer", "Analyst", "Consultant", "Associate", "Lead", "Manager"]


def make_resume(rng: random.Random, number: int) -> tuple[str, str]:
    name = f"{rng.choice(FIRST)} {rng.choice(LAST)}"
    degree, pool = rng.choice(DEGREES)
    city = rng.choice(CITIES)
    years_total = rng.choice([0, 1, 2, 3, 4, 5, 5, 6, 7, 8, 9, 10, 12, 15])
    skills = rng.sample(pool, k=min(len(pool), rng.randint(3, 5)))

    jobs, end_year = [], 2026
    remaining = years_total
    while remaining > 0:
        span = min(remaining, rng.randint(1, 4))
        start_year = end_year - span
        end = "Present" if end_year == 2026 else f"Mar {end_year}"
        jobs.append(f"- {rng.choice(TITLES)}, {rng.choice(COMPANIES)} (Apr {start_year} - {end})")
        end_year, remaining = start_year, remaining - span
    grad_year = end_year

    slug = name.lower().replace(" ", ".")
    text = "\n".join(
        [
            name,
            f"Email: {slug}{number}@example.com | Phone: +91 90000 {number:05d} | Location: {city}",
            "",
            "SUMMARY",
            f"{'Fresher' if not years_total else f'Professional with {years_total} years of experience'} "
            f"skilled in {', '.join(skills[:3])}.",
            "",
            "EXPERIENCE",
            *(jobs or ["- No full-time experience yet; final-year project and internships."]),
            "",
            "EDUCATION",
            f"- {degree}, graduated {grad_year}",
            "",
            "SKILLS",
            ", ".join(skills),
        ]
    )
    return f"resume_{number:04d}_{slug.replace('.', '_')}.txt", text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--out", type=Path, default=Path("synthetic_data/resumes"))
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    for number in range(1, args.count + 1):
        filename, text = make_resume(rng, number)
        (args.out / filename).write_text(text, encoding="utf-8")
    print(f"Wrote {args.count} fictional resumes to {args.out}")


if __name__ == "__main__":
    main()
