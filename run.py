# ============================================================
# KEYSEC Nexus Intelligence — Development Server Entry Point
# File: run.py
# ============================================================
# Usage:
#   python run.py                  # Development server
#   python run.py --init-db        # Initialize / reset database
#   python run.py --create-admin   # Create default admin user
# ============================================================

import os
import sys
import click

from app import create_app, db


app = create_app()


# ============================================================
# CLI COMMANDS
# ============================================================

@app.cli.command("init-db")
def init_db():
    """Initialize the database and create all tables."""
    click.echo("Creating database tables...")
    with app.app_context():
        db.create_all()
        click.echo("Database tables created.")
        _seed_default_data()
        click.echo("Default data seeded.")


@app.cli.command("create-admin")
@click.option("--username", default="admin", prompt="Username")
@click.option("--password", prompt=True, hide_input=True,
              confirmation_prompt=True)
@click.option("--email", default="admin@keysec.local", prompt="Email")
def create_admin(username, password, email):
    """Create or reset the administrator account."""
    from models.user import User
    with app.app_context():
        existing = User.query.filter_by(username=username).first()
        if existing:
            existing.set_password(password)
            existing.role = "admin"
            db.session.commit()
            click.echo(f"Password updated for existing user '{username}'.")
        else:
            user = User(
                username=username,
                email=email,
                role="admin",
                full_name="System Administrator",
                is_active=True
            )
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            click.echo(f"Admin user '{username}' created successfully.")


@app.cli.command("reset-db")
@click.confirmation_option(prompt="This will DELETE all data. Are you sure?")
def reset_db():
    """Drop all tables and recreate them (DEV ONLY)."""
    with app.app_context():
        db.drop_all()
        db.create_all()
        _seed_default_data()
        click.echo("Database reset complete.")


def _seed_default_data():
    """Seed minimal default data needed to run the app."""
    from models.user import User
    from models.slang import SlangTerm

    # Create default admin if none exists
    if not User.query.filter_by(role="admin").first():
        admin = User(
            username="admin",
            email="admin@keysec.local",
            role="admin",
            full_name="System Administrator",
            is_active=True
        )
        admin.set_password("ChangeMe123!")
        db.session.add(admin)
        click.echo("  Default admin created: admin / ChangeMe123!")

    # Seed initial slang terms
    initial_slang = [
        ("green",       "marijuana",     "drug",      "high"),
        ("butter",      "heroin",        "drug",      "high"),
        ("ice",         "methamphetamine","drug",     "high"),
        ("ticket",      "contraband item","contraband","medium"),
        ("kite",        "written note",  "communication","low"),
        ("shank",       "weapon/knife",  "weapon",    "critical"),
        ("shiv",        "weapon/knife",  "weapon",    "critical"),
        ("strap",       "weapon/firearm","weapon",    "critical"),
        ("click",       "gang affiliation","gang",    "high"),
        ("homie",       "gang associate","gang",      "medium"),
        ("the man",     "authority/officer","evasion","medium"),
        ("po-po",       "law enforcement","evasion",  "low"),
        ("five-oh",     "law enforcement","evasion",  "low"),
        ("drop a kite", "send a message","communication","low"),
        ("city",        "cigarettes",    "contraband","medium"),
        ("rocket fuel", "pruno/alcohol", "drug",      "high"),
    ]

    for term, meaning, category, risk in initial_slang:
        if not SlangTerm.query.filter_by(term=term).first():
            s = SlangTerm(
                term=term,
                meaning=meaning,
                category=category,
                risk_level=risk,
                confirmed=True,
                source="system_default"
            )
            db.session.add(s)

    db.session.commit()


# ============================================================
# ENTRY POINT
# ============================================================

if __name__ == "__main__":
    # Parse simple CLI flags when run directly (not via flask CLI)
    if "--init-db" in sys.argv:
        with app.app_context():
            db.create_all()
            _seed_default_data()
            print("Database initialized.")
        sys.exit(0)

    if "--create-admin" in sys.argv:
        with app.app_context():
            from models.user import User
            u = User(
                username="admin",
                email="admin@keysec.local",
                role="admin",
                full_name="System Administrator",
                is_active=True
            )
            u.set_password("ChangeMe123!")
            db.session.add(u)
            db.session.commit()
            print("Admin user created: admin / ChangeMe123!")
        sys.exit(0)

    # Start development server
    print(f"\n{'='*60}")
    print(f"  KEYSEC Nexus Intelligence")
    print(f"  Facility : {app.config['FACILITY_NAME']}")
    print(f"  Model    : {app.config['LLM_MODEL_NAME']}")
    print(f"  Provider : {app.config['LLM_PROVIDER_NAME']}")
    print(f"  DB       : {app.config['SQLALCHEMY_DATABASE_URI']}")
    print(f"{'='*60}\n")

    app.run(
        host=os.getenv("FLASK_HOST", "127.0.0.1"),
        port=int(os.getenv("FLASK_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG") == "1",
        use_reloader=os.getenv("FLASK_DEBUG") == "1"
    )
