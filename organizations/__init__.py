"""Organisations: the level above the apps (Kickerliga, Buzzinga).

People belong to one or more organisations; each organisation has the apps it may use switched on.
Only the site admin (superuser) creates organisations and names their admins.

Phase 1 (docs/ORGANISATIONEN_PLAN.md): the models, the active organisation of a request and the
helpers in ``organizations.access``. The apps do not check them yet.

Self-contained (imports nothing from the other apps of this project), so it can move into its own
package once the Kickerliga needs it.
"""
