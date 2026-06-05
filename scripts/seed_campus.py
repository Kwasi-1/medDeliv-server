"""
MedDeliv Campus Delivery Seeding Script
Seeds Ghanaian universities, halls, and delivery rates.
"""
from __future__ import annotations
import sys
import os
from decimal import Decimal

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import create_app
from helpers.extensions.database import db
from models.campus import University, Hall, DeliveryRate


def seed_campus_data():
    """Seed universities, halls, and delivery rates"""
    # 1. Define Universities and their Halls
    universities_data = [
        {
            "name": "University of Ghana",
            "slug": "ug",
            "city": "Accra",
            "halls": [
                "Commonwealth",
                "Volta",
                "Mensah Sarbah",
                "Elizabeth Frances Sey",
                "Akuafo",
                "Valco",
                "Pentagon",
                "Casely-Hayford",
            ]
        },
        {
            "name": "Kwame Nkrumah University of Science and Technology",
            "slug": "knust",
            "city": "Kumasi",
            "halls": [
                "Unity",
                "Independence",
                "University Hall",
                "Queen Elizabeth II",
                "Katanga",
                "University Hall Annex",
            ]
        },
        {
            "name": "University of Cape Coast",
            "slug": "ucc",
            "city": "Cape Coast",
            "halls": [
                "Adehye",
                "Casford",
                "Oguaa",
                "Effutu",
                "Atlantic",
            ]
        },
        {
            "name": "University for Development Studies",
            "slug": "uds",
            "city": "Tamale",
            "halls": [
                "Nkrumah Hall",
                "Gbewaa Hall",
                "Limann Hall",
                "UDS Hostel",
            ]
        },
        {
            "name": "Ashesi University",
            "slug": "ashesi",
            "city": "Berekuso",
            "halls": [
                "Walter Hall",
                "Masolo Hall",
                "Wangari Hall",
                "Ashesi Hostel",
            ]
        }
    ]

    print("--- Seeding Universities and Halls ---")
    for uni_info in universities_data:
        # Check if university exists by slug
        uni = University.query.filter_by(slug=uni_info["slug"]).first()
        if not uni:
            uni = University(
                name=uni_info["name"],
                slug=uni_info["slug"],
                city=uni_info["city"],
                is_active=True
            )
            db.session.add(uni)
            db.session.flush()  # to get the ID
            print(f"✓ Created University: {uni.name}")
        else:
            print(f"- University exists: {uni.name}")

        # Seed Halls
        for hall_name in uni_info["halls"]:
            hall = Hall.query.filter_by(name=hall_name, university_id=uni.id).first()
            if not hall:
                hall = Hall(
                    name=hall_name,
                    university_id=uni.id,
                    is_active=True
                )
                db.session.add(hall)
                print(f"  ✓ Created Hall: {hall_name}")
            else:
                print(f"  - Hall exists: {hall_name}")

        # Seed DeliveryRate for this university
        rate = DeliveryRate.query.filter_by(university_id=uni.id).first()
        if not rate:
            rate = DeliveryRate(
                university_id=uni.id,
                label=f"{uni.name} Campus Delivery",
                fee=Decimal("10.00"),
                is_active=True
            )
            db.session.add(rate)
            print(f"✓ Created Delivery Rate for {uni.name}: GHS 10.00")
        else:
            print(f"- Delivery Rate exists for {uni.name}: GHS {rate.fee}")

    # 2. Seed Default Off-Campus Delivery Rate (university_id=None)
    off_campus_rate = DeliveryRate.query.filter_by(university_id=None).first()
    if not off_campus_rate:
        off_campus_rate = DeliveryRate(
            university_id=None,
            label="Off-Campus Delivery",
            fee=Decimal("20.00"),
            is_active=True
        )
        db.session.add(off_campus_rate)
        print("✓ Created Default Off-Campus Delivery Rate: GHS 20.00")
    else:
        print(f"- Default Off-Campus Delivery Rate exists: GHS {off_campus_rate.fee}")

    db.session.commit()
    print("--- Seeding Completed Successfully ---")


def run():
    app = create_app()
    with app.app_context():
        seed_campus_data()


if __name__ == "__main__":
    run()
