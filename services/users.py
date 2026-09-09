"""User bookkeeping for stats and broadcast."""


class UserStore:
    def __init__(self, db):
        self.db = db

    async def register(self, tg_user) -> None:
        """Idempotent upsert of a Telegram user (bots are ignored)."""
        if tg_user is None or tg_user.is_bot:
            return
        await self.db.upsert_user(
            tg_user.id,
            tg_user.username,
            tg_user.first_name,
        )

    async def total(self) -> int:
        """Active (non-blocked) users."""
        return await self.db.count_users(blocked=False)

    async def blocked(self) -> int:
        return await self.db.count_users(blocked=True)

    async def all_ids(self) -> list:
        return await self.db.all_user_ids(active_only=True)

    async def mark_blocked(self, user_id: int, blocked: bool = True) -> None:
        await self.db.set_blocked(user_id, blocked)
