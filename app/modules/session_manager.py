"""
In-memory session management for ATC practice platform.
Dict-based storage suitable for serverless with client-side state fallback.
"""

import uuid
import logging
from datetime import datetime, timezone

logger = logging.getLogger(__name__)


class SessionManager:
    """Manages ATC practice sessions in memory."""

    def __init__(self):
        self.sessions = {}

    def create_session(
        self,
        airport: str,
        scenario: str,
        traffic_density: int,
        callsign: str,
        flight_number: str,
        api_key: str = None,
    ) -> str:
        """
        Create a new ATC practice session.

        Returns:
            The session_id string.
        """
        try:
            session_id = str(uuid.uuid4())
            session = {
                "session_id": session_id,
                "airport": airport,
                "scenario": scenario,
                "traffic_density": traffic_density,
                "callsign": callsign,
                "flight_number": flight_number,
                "conversation_history": [],
                "atis_info": None,
                "status": "initializing",
                "created_at": datetime.now(timezone.utc).isoformat(),
            }
            self.sessions[session_id] = session
            logger.info("Session created: %s", session_id)
            return session_id
        except Exception as e:
            logger.error("Error creating session: %s", e)
            raise

    def get_session(self, session_id: str) -> dict | None:
        """
        Retrieve a session by its ID.

        Returns:
            Session dict or None if not found.
        """
        try:
            session = self.sessions.get(session_id)
            if session is None:
                logger.warning("Session not found: %s", session_id)
            return session
        except Exception as e:
            logger.error("Error getting session %s: %s", session_id, e)
            return None

    def add_message(
        self,
        session_id: str,
        role: str,
        message: str,
        frequency: str = None,
    ) -> None:
        """
        Append a message to a session's conversation history.

        Args:
            session_id: The session UUID
            role: Message role ('pilot', 'atc', 'system', 'npc')
            message: The message text
            frequency: Optional frequency the message was sent on
        """
        try:
            session = self.sessions.get(session_id)
            if session is None:
                logger.warning("Cannot add message, session not found: %s", session_id)
                return

            entry = {
                "role": role,
                "message": message,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            }
            if frequency is not None:
                entry["frequency"] = frequency

            session["conversation_history"].append(entry)
            logger.debug(
                "Message added to session %s: role=%s", session_id, role
            )
        except Exception as e:
            logger.error("Error adding message to session %s: %s", session_id, e)

    def update_atis(self, session_id: str, atis_info: dict) -> None:
        """
        Store ATIS data for a session.

        Args:
            session_id: The session UUID
            atis_info: Dict containing ATIS fields (runway_in_use, wind, etc.)
        """
        try:
            session = self.sessions.get(session_id)
            if session is None:
                logger.warning("Cannot update ATIS, session not found: %s", session_id)
                return
            session["atis_info"] = atis_info
            logger.info("ATIS updated for session %s", session_id)
        except Exception as e:
            logger.error("Error updating ATIS for session %s: %s", session_id, e)

    def get_conversation_history(self, session_id: str) -> list:
        """
        Get the conversation history for a session.

        Returns:
            List of message dicts, or empty list if session not found.
        """
        try:
            session = self.sessions.get(session_id)
            if session is None:
                logger.warning(
                    "Cannot get history, session not found: %s", session_id
                )
                return []
            return session["conversation_history"]
        except Exception as e:
            logger.error(
                "Error getting conversation history for %s: %s", session_id, e
            )
            return []

    def export_session(self, session_id: str) -> dict | None:
        """
        Export full session data for client-side storage.

        Returns:
            Complete session dict, or None if not found.
        """
        try:
            session = self.sessions.get(session_id)
            if session is None:
                logger.warning("Cannot export, session not found: %s", session_id)
                return None
            return dict(session)
        except Exception as e:
            logger.error("Error exporting session %s: %s", session_id, e)
            return None

    def import_session(self, data: dict) -> str:
        """
        Restore a session from client-side data.

        Args:
            data: Full session dict previously exported.

        Returns:
            The session_id of the restored session.
        """
        try:
            session_id = data.get("session_id")
            if not session_id:
                session_id = str(uuid.uuid4())
                data["session_id"] = session_id

            self.sessions[session_id] = data
            logger.info("Session imported: %s", session_id)
            return session_id
        except Exception as e:
            logger.error("Error importing session: %s", e)
            raise

    def delete_session(self, session_id: str) -> None:
        """
        Delete a session by its ID.
        """
        try:
            if session_id in self.sessions:
                del self.sessions[session_id]
                logger.info("Session deleted: %s", session_id)
            else:
                logger.warning("Cannot delete, session not found: %s", session_id)
        except Exception as e:
            logger.error("Error deleting session %s: %s", session_id, e)
