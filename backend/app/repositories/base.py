"""Shared repository plumbing.

Repositories are constructed eagerly by the services, but the session they are
given is ``AsyncSession | None``: ``session_dependency`` yields ``None`` when no
engine could be built, because Postgres is a cache here and a missing one has to
degrade rather than fail (see ``app/db/session.py``).

That optionality stops at this class. Every repository call is routed through
:func:`app.db.session.guarded`, which never invokes its work callable when the
session is ``None`` — so :attr:`Repository.session` is only ever reached on a
path where a live session exists. Narrowing here rather than at each of the ~40
call sites means the query methods can be written against a plain
``AsyncSession``, and a genuine ordering mistake (a repository call made outside
``guarded``) raises something that names the problem instead of surfacing as
``AttributeError: 'NoneType' object has no attribute 'execute'``.
"""

from __future__ import annotations

from sqlalchemy.ext.asyncio import AsyncSession


class NoSessionError(RuntimeError):
    """A repository was used without a database session.

    Not an outage — ``guarded`` already absorbs those. This means a query was
    issued outside ``guarded``, which is a wiring bug in the calling service.
    """


class Repository:
    """Base for repositories that may be built without a live session."""

    def __init__(self, session: AsyncSession | None) -> None:
        self._session = session

    @property
    def session(self) -> AsyncSession:
        if self._session is None:
            raise NoSessionError(
                f"{type(self).__name__} was used without a database session; "
                "repository calls must go through app.db.session.guarded()"
            )
        return self._session

    async def commit(self) -> None:
        """Commit the unit of work shared by every repository on this session."""
        await self.session.commit()
