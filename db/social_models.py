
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
    Date,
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

    status = Column(
        String(16),
        default="pending",
        nullable=False,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    accepted_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

class StreakDailyActivity(Base):
    __tablename__ = "streak_daily_activity"

    __table_args__ = (
        UniqueConstraint(
            "pair_id",
            "activity_date",
            name="uq_streak_daily_activity",
        ),
    )

    id = Column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )

    pair_id = Column(
        Integer,
        ForeignKey(
            "streak_pairs.id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    activity_date = Column(
        Date,
        nullable=False,
    )

    a_active = Column(
        Boolean,
        default=False,
        nullable=False,
    )

    b_active = Column(
        Boolean,
        default=False,
        nullable=False,
    )

    completed_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

class DailyChatStats(Base):
    __tablename__ = "daily_chat_stats"

    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "peer_id",
            "activity_date",
            name="uq_daily_chat_stats",
        ),
    )

    id = Column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )

    owner_id = Column(
        BigInteger,
        ForeignKey(
            "user_sessions.bot_user_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    peer_id = Column(
        BigInteger,
        nullable=False,
    )

    activity_date = Column(
        Date,
        nullable=False,
    )

    messages_sent = Column(
        Integer,
        default=0,
        nullable=False,
    )

    messages_received = Column(
        Integer,
        default=0,
        nullable=False,
    )

    photos_sent = Column(
        Integer,
        default=0,
        nullable=False,
    )

    videos_sent = Column(
        Integer,
        default=0,
        nullable=False,
    )

    stickers_sent = Column(
        Integer,
        default=0,
        nullable=False,
    )

    voice_messages_sent = Column(
        Integer,
        default=0,
        nullable=False,
    )

    voice_duration_seconds = Column(
        BigInteger,
        default=0,
        nullable=False,
    )

    video_notes_sent = Column(
        Integer,
        default=0,
        nullable=False,
    )

    documents_sent = Column(
        Integer,
        default=0,
        nullable=False,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

class ProcessedEvent(Base):
    __tablename__ = "processed_events"

    __table_args__ = (
        UniqueConstraint(
            "owner_id",
            "chat_id",
            "message_id",
            name="uq_processed_event",
        ),
    )

    id = Column(
        BigInteger,
        primary_key=True,
        autoincrement=True,
    )

    owner_id = Column(
        BigInteger,
        ForeignKey(
            "user_sessions.bot_user_id",
            ondelete="CASCADE",
        ),
        nullable=False,
    )

    chat_id = Column(
        BigInteger,
        nullable=False,
    )

    message_id = Column(
        BigInteger,
        nullable=False,
    )

    processed_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

class SocialEventHash(Base):
    __tablename__ = "social_event_hashes"

    event_hash = Column(
        String(64),
        primary_key=True,
    )

    expires_at = Column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )


class SocialInviteLink(Base):
    __tablename__ = "social_invite_links"

    token_hash = Column(
        String(64),
        primary_key=True,
    )

    owner_id = Column(
        BigInteger,
        ForeignKey(
            "user_sessions.bot_user_id",
            ondelete="CASCADE",
        ),
        nullable=False,
        index=True,
    )

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    expires_at = Column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
    )

    used_at = Column(
        DateTime(timezone=True),
        nullable=True,
    )
