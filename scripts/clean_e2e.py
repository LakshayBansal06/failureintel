"""Hide incidents created by the end-to-end tests from retrieval and answers.

The E2E journey runs against the live dev database and files a real incident titled "E2E ..." on FAN-310. Without
this step those test incidents show up in later answers as if they were plant history. They are not deleted (the
audit trail and the investigation stay intact); they are marked non-retrievable with provenance "e2e_test" and
re-indexed. Playwright runs this automatically after the E2E suite (apps/web/e2e/teardown.ts).

    python -m scripts.clean_e2e
"""

from __future__ import annotations

from sqlalchemy import select

from services.core.db import session_scope
from services.core.models import E2E_PROVENANCE, Incident
from services.retrieval.index import get_indexes, index_incident


def main() -> int:
    with session_scope() as db:
        incs = db.scalars(select(Incident).where(Incident.title.like("E2E %"), Incident.provenance != E2E_PROVENANCE)).all()
        for inc in incs:
            inc.retrievable = False
            inc.provenance = E2E_PROVENANCE
        db.flush()
        for inc in incs:
            index_incident(db, inc.incident_id, save=False)
        if incs:
            get_indexes().save()
        print(f"hid {len(incs)} E2E test incident(s): {', '.join(i.incident_id for i in incs) or 'none'}")
        return len(incs)


if __name__ == "__main__":
    main()
