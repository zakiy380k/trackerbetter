from sqlalchemy import (
    Column,
    Integer,
    BigInteger,
    String,
    Boolean,
    ForeignKey,
    DateTime,
    UniqueConstraint,
    CheckConstraint,
    func,
)

from db.base import Base


class SocialSettings(Base):
    __tablename__ = "social_settings"

    user_id = Column(BigInteger,
                      ForeignKey(
                          "user_sessions.bot_user_id",
                          ondelete="CASCADE",
                        ),
                        primary_key=True,)

    streaks_enabled = Column(Boolean, nullable=False, default=False)

    analytics_enabled = Column(Boolean, nullable=False, default=False)
    notifications_enabled = Column(Boolean, nullable=False, default=True)
    card_theme = Column(String(50), nullable=False, default="classic")

    created_at = Column(DateTime(timezone=True), nullable=False, server_default=func.now())


class StreakPair(Base):
    __tablename__= "streak_pairs"

    __table_args__ = (
        UniqueConstraint(
            "user_a_id",
            "user_b_id",
            name="unique_streak_pair",
        ),
        CheckConstraint(
            "user_a_id < user_b_id",
            name="ck_streak_pair_order",
        ),
        CheckConstraint(
            "invited_by = user_a_id OR invited_by = user_b_id",
            name="ck_streak_pair_inviter",
        ),
        CheckConstraint(
            "status IN ('pending', 'active', 'declined', 'cancelled')",
            name="ck_streak_pair_status",
        ),
    )

    id = Column(
        Integer,
        primary_key=True,
        autoincrement=True,
    )
    user_a_id = Column(
        BigInteger,
        ForeignKey(
            "user_sessions.bot_user_id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )
    user_b_id = Column(
        BigInteger,
        ForeignKey(
            "user_sessions.bot_user_id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    invited_by = Column(
        BigInteger,
        nullable=False,
    )