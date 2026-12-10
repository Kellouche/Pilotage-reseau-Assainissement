"""
================================================================================
Projet : DrainPilot 5.2 - Plateforme d'Assainissement Urbain & Calcul SWMM
Auteur : Dr Abdelhakim KELLOUCHE
Date de création : 2026-12-10
Date de modification : 2026-12-10
Objet : Non-régression — deux inscriptions simultanées avec le même nom
        d'organisation ne doivent plus produire d'HTTP 500 (collision sur la
        contrainte d'unicité organizations.slug, révélée par les tests e2e
        exécutés en parallèle).
================================================================================
"""

from api.core.auth import create_user_with_org
from api.database import SessionLocal
from api.models import Membership, Organization, Project, User

SLUG = "org-course-slug"
EMAILS = ["course_slug_a@example.com", "course_slug_b@example.com"]


def _nettoyer(db):
    orgs = [o.id for o in db.query(Organization).filter(Organization.slug.like(f"{SLUG}%"))]
    users = [u.id for u in db.query(User).filter(User.email.in_(EMAILS))]
    db.query(Membership).filter(Membership.org_id.in_(orgs)).delete(synchronize_session=False)
    db.query(Project).filter(Project.org_id.in_(orgs)).delete(synchronize_session=False)
    db.query(User).filter(User.id.in_(users)).delete(synchronize_session=False)
    db.query(Organization).filter(Organization.id.in_(orgs)).delete(synchronize_session=False)
    db.commit()


class _ResultatVide:
    def scalar_one_or_none(self):
        return None


def test_collision_de_slug_concurrente_est_absorbee(monkeypatch):
    db = SessionLocal()
    try:
        _nettoyer(db)
        # Première inscription : prend le slug « propre ».
        _, org_a, _ = create_user_with_org(db, EMAILS[0], "MotDePasse!Solide2026",
                                           org_name="Org Course Slug")
        assert org_a.slug == SLUG

        # Seconde inscription concurrente : sa vérification préalable a lu la
        # base AVANT le commit de la première, elle croit donc le slug libre.
        execute_reel = db.execute

        def execute_lecture_perimee(stmt, *args, **kwargs):
            if "WHERE organizations.slug =" in str(stmt):
                return _ResultatVide()
            return execute_reel(stmt, *args, **kwargs)

        monkeypatch.setattr(db, "execute", execute_lecture_perimee)
        user_b, org_b, _ = create_user_with_org(db, EMAILS[1], "MotDePasse!Solide2026",
                                                org_name="Org Course Slug")
        monkeypatch.undo()

        assert org_b.slug != SLUG
        assert org_b.slug.startswith(f"{SLUG}-")
        # La seconde organisation et son utilisateur sont bien persistés.
        db.expire_all()
        assert db.get(Organization, org_b.id) is not None
        assert db.get(User, user_b.id) is not None
    finally:
        monkeypatch.undo()
        _nettoyer(db)
        db.close()
