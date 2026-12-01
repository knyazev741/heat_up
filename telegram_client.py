import httpx
import logging
from typing import Dict, Any, Optional
from config import settings
from telegram_tl_helpers import (
    make_get_dialogs_query,
    make_resolve_username_query,
    make_get_history_query,
    make_input_peer_channel,
    make_input_peer_user,
    make_input_peer_chat,
    make_get_peer_dialogs_query,
    make_read_history_query,
    make_import_contacts_query,
    make_send_message_query,
    make_create_chat_query,
    make_export_chat_invite_query,
    make_add_chat_user_query,
    make_input_user,
)

logger = logging.getLogger(__name__)


class TelegramAPIClient:
    """Wrapper for Telegram session management API"""
    
    def __init__(self, base_url: str = None, api_key: str = None):
        self.base_url = base_url or settings.telegram_api_base_url
        self.api_key = api_key or settings.telegram_api_key
        self.client = httpx.AsyncClient(timeout=30.0)
        
    async def close(self):
        await self.client.aclose()
        
    def _get_headers(self) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers
    
    async def join_chat(self, session_id: str, chat_id: str, request_id: str | None = None) -> Dict[str, Any]:
        """
        Join a channel or chat
        
        Args:
            session_id: Telegram session UID
            chat_id: Channel username (e.g., @durov) or invite link
            
        Returns:
            API response
        """
        url = f"{self.base_url}/api/external/sessions/{session_id}/rpc/join_chat"
        payload = {
            "method": "join_chat",
            "params": {
                "chat_id": chat_id
            }
        }
        
        logger.info(f"Joining chat {chat_id} for session {session_id}")

        try:
            headers = self._get_headers()
            if request_id:
                headers["X-Request-ID"] = request_id
            response = await self.client.post(
                url,
                json=payload,
                headers=headers
            )
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException as e:
            logger.error(f"Timeout joining chat {chat_id}: {str(e)}")
            return {"error": str(e), "error_type": "TIMEOUT"}
        except (httpx.NetworkError, httpx.ConnectError) as e:
            logger.error(f"Network error joining chat {chat_id}: {str(e)}")
            return {"error": str(e), "error_type": "NETWORK"}
        except httpx.HTTPStatusError as e:
            logger.error(f"Failed to join chat {chat_id}: {e.response.text}")
            return {"error": str(e), "status_code": e.response.status_code, "error_type": "HTTP_ERROR"}
        except Exception as e:
            logger.error(f"Error joining chat {chat_id}: {str(e)}")
            return {"error": str(e), "error_type": "UNKNOWN_ERROR"}
    
    async def send_message(
        self, 
        session_id: str, 
        chat_id: str, 
        text: str,
        disable_notification: bool = True
    ) -> Dict[str, Any]:
        """
        Send a message to a chat
        
        Args:
            session_id: Telegram session UID
            chat_id: Chat ID or username
            text: Message text
            disable_notification: Send silently
            
        Returns:
            API response
        """
        url = f"{self.base_url}/api/external/sessions/{session_id}/rpc/send_message"
        payload = {
            "method": "send_message",
            "params": {
                "chat_id": chat_id,
                "text": text,
                "disable_notification": disable_notification
            }
        }
        
        logger.info(f"Sending message to {chat_id} for session {session_id}")
        
        try:
            response = await self.client.post(
                url,
                json=payload,
                headers=self._get_headers()
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"Failed to send message: {e.response.text}")
            return {"error": str(e), "status_code": e.response.status_code}
        except Exception as e:
            logger.error(f"Error sending message: {str(e)}")
            return {"error": str(e)}
    
    async def invoke_raw(
        self, 
        session_id: str, 
        query: str,
        retries: int = 10,
        timeout: int = 15,
        request_id: str | None = None,
    ) -> Dict[str, Any]:
        """
        Invoke raw Telegram RPC method
        
        Args:
            session_id: Telegram session UID
            query: Raw TL query (e.g., GetDialogsRequest)
            retries: Number of retries
            timeout: Request timeout
            
        Returns:
            API response
        """
        url = f"{self.base_url}/api/external/sessions/{session_id}/rpc/invoke"
        payload = {
            "method": "invoke",
            "params": {
                "query": query,
                "retries": retries,
                "timeout": timeout
            }
        }
        
        logger.info(f"Invoking raw query for session {session_id}")
        logger.debug(f"Query: {query[:200]}..." if len(query) > 200 else f"Query: {query}")

        try:
            headers = self._get_headers()
            if request_id:
                headers["X-Request-ID"] = request_id
            response = await self.client.post(
                url,
                json=payload,
                headers=headers
            )
            response.raise_for_status()
            return response.json()
        except httpx.TimeoutException as e:
            logger.error(f"Timeout invoking raw query: {str(e)}")
            return {"error": str(e), "error_type": "TIMEOUT"}
        except (httpx.NetworkError, httpx.ConnectError) as e:
            logger.error(f"Network error invoking raw query: {str(e)}")
            return {"error": str(e), "error_type": "NETWORK"}
        except httpx.HTTPStatusError as e:
            logger.error(f"Failed to invoke raw query: {e.response.text}")
            return {"error": str(e), "status_code": e.response.status_code, "error_type": "HTTP_ERROR"}
        except Exception as e:
            logger.error(f"Error invoking raw query: {str(e)}")
            return {"error": str(e), "error_type": "UNKNOWN_ERROR"}
    
    async def set_idle(self, session_id: str) -> Dict[str, Any]:
        """
        Set session to idle state
        
        Args:
            session_id: Telegram session UID
            
        Returns:
            API response
        """
        url = f"{self.base_url}/api/external/sessions/{session_id}/idle"
        
        logger.info(f"Setting session {session_id} to idle")
        
        try:
            response = await self.client.post(
                url,
                headers=self._get_headers()
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"Failed to set idle: {e.response.text}")
            return {"error": str(e), "status_code": e.response.status_code}
        except Exception as e:
            logger.error(f"Error setting idle: {str(e)}")
            return {"error": str(e)}
    
    async def get_dialogs(self, session_id: str, limit: int = 20) -> Dict[str, Any]:
        """
        Get user's dialogs (chats/channels) - simulates browsing
        
        Args:
            session_id: Telegram session UID
            limit: Number of dialogs to fetch
            
        Returns:
            API response
        """
        # Create proper TL query using pylogram
        query = make_get_dialogs_query(limit=limit)
        return await self.invoke_raw(session_id, query)
    
    async def send_reaction(
        self,
        session_id: str,
        chat_id: str,
        message_id: int,
        emoji: str = "👍",
        request_id: str | None = None,
    ) -> Dict[str, Any]:
        """
        Send a reaction to a message using raw TL method
        
        Args:
            session_id: Telegram session UID
            chat_id: Chat ID or username
            message_id: Message ID to react to
            emoji: Emoji reaction (default: 👍)
            
        Returns:
            API response
        """
        logger.info(f"Sending reaction {emoji} to message {message_id} in {chat_id}")
        
        # First resolve the peer to get InputPeer
        peer_info = await self.resolve_peer(session_id, chat_id)
        if not peer_info.get("success"):
            return {"error": f"Could not resolve peer: {peer_info.get('error')}"}
        
        input_peer = peer_info.get("input_peer")
        if not input_peer:
            return {"error": "No input_peer in resolved peer info"}
        
        # Build raw TL query for SendReaction
        # Using pylogram.raw.functions.messages.SendReaction
        query = (
            f"pylogram.raw.functions.messages.SendReaction("
            f"peer={input_peer!r}, "
            f"msg_id={message_id}, "
            f"reaction=[pylogram.raw.types.ReactionEmoji(emoticon='{emoji}')])"
        )
        
        try:
            result = await self.invoke_raw(session_id, query, request_id=request_id)
            if result.get("error"):
                logger.error(f"Failed to send reaction: {result.get('error')}")
                return result
            logger.info(f"✅ Reaction {emoji} sent to msg #{message_id}")
            return {"success": True, "result": result}
        except Exception as e:
            logger.error(f"Error sending reaction: {str(e)}")
            return {"error": str(e)}
    
    async def get_channel_messages(
        self,
        session_id: str,
        chat_id: str,
        limit: int = 10
    ) -> Dict[str, Any]:
        """
        Get messages from a channel (for reading/reacting)
        
        Args:
            session_id: Telegram session UID
            chat_id: Channel ID or username
            limit: Number of messages to fetch
            
        Returns:
            API response with messages
        """
        url = f"{self.base_url}/api/external/sessions/{session_id}/rpc"
        payload = {
            "method": "get_chat_messages",
            "params": {
                "chat_id": chat_id,
                "limit": limit
            }
        }
        
        logger.info(f"Getting {limit} messages from {chat_id}")
        
        try:
            response = await self.client.post(
                url,
                json=payload,
                headers=self._get_headers()
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"Failed to get messages: {e.response.text}")
            return {"error": str(e), "status_code": e.response.status_code}
        except Exception as e:
            logger.error(f"Error getting messages: {str(e)}")
            return {"error": str(e)}
    
    async def get_session_info(self, session_id: str) -> Dict[str, Any]:
        """
        Get session information including premium status
        
        Args:
            session_id: Telegram session UID
            
        Returns:
            Session data with is_premium and premium_end_date fields
        """
        url = f"{self.base_url}/api/external/sessions/{session_id}"
        
        logger.debug(f"Getting session info for {session_id}")
        
        try:
            response = await self.client.get(
                url,
                headers=self._get_headers()
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(f"Failed to get session info: {e.response.text}")
            return {"error": str(e), "status_code": e.response.status_code}
        except Exception as e:
            logger.error(f"Error getting session info: {str(e)}")
            return {"error": str(e)}
    
    async def resolve_username(self, session_id: str, username: str) -> Dict[str, Any]:
        """
        Resolve username to check if it exists and get channel/user info
        
        Args:
            session_id: Telegram session UID
            username: Username to resolve (with or without @)
            
        Returns:
            API response with peer info or error
        """
        from telegram_tl_helpers import make_resolve_username_query
        
        username = username.lstrip('@')
        logger.debug(f"Resolving username @{username}")
        
        query = make_resolve_username_query(username)
        return await self.invoke_raw(session_id, query)
    
    async def resolve_chat(self, session_id: str, chat_username: str) -> Dict[str, Any]:
        """
        Resolve chat using high-level API (more reliable than low-level TL)
        
        Args:
            session_id: Telegram session UID  
            chat_username: Chat username (with or without @)
            
        Returns:
            API response with chat info or error
        """
        # Используем высокоуровневое API из OpenAPI (надежнее чем TL invoke)
        url = f"{self.base_url}/api/external/chats/resolve"
        payload = {
            "chat": chat_username,  # @ будет удален автоматически на сервере
            "session_id": int(session_id),
            "join_invite_link": False,  # НЕ вступать, только проверить
            "collect_extra_analytics": False,
            "timeout": 15,
            "max_attempts": 2
        }
        
        logger.info(f"🔍 Resolving chat {chat_username} using high-level API")
        
        try:
            response = await self.client.post(
                url,
                json=payload,
                headers=self._get_headers(),
                timeout=20.0
            )
            response.raise_for_status()
            result = response.json()
            
            # Проверяем результат
            if result.get("success"):
                logger.info(f"✅ Chat {chat_username} exists and is accessible")
                return {"success": True, "result": result}
            else:
                error = result.get("error", "Unknown error")
                error_code = result.get("error_code", "")
                logger.warning(f"⚠️ Chat {chat_username} resolve failed: {error} (code: {error_code})")
                return {"success": False, "error": error, "error_code": error_code}
                
        except httpx.HTTPStatusError as e:
            logger.error(f"❌ HTTP error resolving {chat_username}: {e.response.text}")
            return {"success": False, "error": str(e), "status_code": e.response.status_code}
        except Exception as e:
            logger.error(f"❌ Error resolving {chat_username}: {str(e)}")
            return {"success": False, "error": str(e)}

    def _extract_resolve_payload(self, response: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Extract contacts.ResolvedPeer payload from invoke response"""

        if not isinstance(response, dict):
            return None

        result = response.get("result")

        if isinstance(result, dict) and "peer" in result:
            return result

        # Sometimes result is wrapped under another "result" key
        if isinstance(result, dict) and "result" in result and isinstance(result["result"], dict):
            nested = result["result"]
            if "peer" in nested:
                return nested

        return None

    def _build_peer_info(self, payload: Dict[str, Any], username: str) -> Dict[str, Any]:
        """Convert contacts.ResolvedPeer payload into convenient structure"""

        peer = payload.get("peer", {}) or {}
        peer_type = peer.get("_") or ""

        info: Dict[str, Any] = {
            "peer_raw": peer,
            "username": username.lstrip('@'),
            "raw_payload": payload
        }

        if "PeerChannel" in peer_type:
            channel_id = peer.get("channel_id")
            channel_data = None
            for chat in payload.get("chats", []):
                if chat.get("id") == channel_id:
                    channel_data = chat
                    break

            if not channel_data:
                raise ValueError("Channel data missing in resolve response")

            access_hash = channel_data.get("access_hash")
            if access_hash is None:
                raise ValueError("Channel access_hash missing in resolve response")

            input_peer = make_input_peer_channel(channel_id, access_hash)
            chat_type = channel_data.get("type") or "channel"
            if channel_data.get("megagroup"):
                chat_type = "supergroup"
            elif channel_data.get("broadcast"):
                chat_type = "channel"

            members_count = (
                channel_data.get("participants_count")
                or channel_data.get("participant_count")
                or channel_data.get("members_count")
            )

            info.update({
                "peer_type": "channel",
                "peer_id": channel_id,
                "access_hash": access_hash,
                "input_peer": input_peer,
                "chat_type": chat_type,
                "chat_data": channel_data,
                "title": channel_data.get("title"),
                "members_count": members_count
            })

        elif "PeerChat" in peer_type:
            chat_id = peer.get("chat_id")
            chat_data = None
            for chat in payload.get("chats", []):
                if chat.get("id") == chat_id:
                    chat_data = chat
                    break

            input_peer = make_input_peer_chat(chat_id)

            members_count = (
                (chat_data or {}).get("participants_count")
                or (chat_data or {}).get("participant_count")
                or (chat_data or {}).get("members_count")
            )

            info.update({
                "peer_type": "chat",
                "peer_id": chat_id,
                "input_peer": input_peer,
                "chat_type": (chat_data or {}).get("type") or "group",
                "chat_data": chat_data or {},
                "title": (chat_data or {}).get("title"),
                "members_count": members_count
            })

        elif "PeerUser" in peer_type:
            user_id = peer.get("user_id")
            user_data = None
            for user in payload.get("users", []):
                if user.get("id") == user_id:
                    user_data = user
                    break

            if not user_data:
                raise ValueError("User data missing in resolve response")

            access_hash = user_data.get("access_hash")
            if access_hash is None:
                raise ValueError("User access_hash missing in resolve response")

            input_peer = make_input_peer_user(user_id, access_hash)

            info.update({
                "peer_type": "user",
                "peer_id": user_id,
                "access_hash": access_hash,
                "input_peer": input_peer,
                "user_data": user_data,
                "title": f"{user_data.get('first_name', '')} {user_data.get('last_name', '')}".strip(),
                "chat_type": "private"
            })

        else:
            raise ValueError(f"Unsupported peer type: {peer_type}")

        return info

    async def resolve_peer(self, session_id: str, chat_username: str) -> Dict[str, Any]:
        """Resolve username and build InputPeer information"""

        response = await self.resolve_username(session_id, chat_username)

        if response.get("error") and not response.get("result"):
            return {"success": False, "error": response.get("error")}

        payload = self._extract_resolve_payload(response)

        if not payload:
            error_msg = response.get("error") or "Failed to parse resolve response"
            return {"success": False, "error": error_msg}

        try:
            info = self._build_peer_info(payload, chat_username)
            info["success"] = True
            return info
        except ValueError as exc:
            logger.error(f"Failed to build peer info for {chat_username}: {exc}")
            return {"success": False, "error": str(exc)}

    def _find_matching_dialog(
        self,
        dialogs_result: Dict[str, Any],
        peer_info: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        """Find dialog entry matching the resolved peer"""

        if not isinstance(dialogs_result, dict):
            return None

        dialogs = dialogs_result.get("dialogs")
        if not isinstance(dialogs, list):
            return None

        target_type = peer_info.get("peer_type")
        target_id = peer_info.get("peer_id")

        for dialog in dialogs:
            if not isinstance(dialog, dict):
                continue

            peer = dialog.get("peer") or {}
            if not isinstance(peer, dict):
                continue

            if target_type == "channel" and peer.get("channel_id") == target_id:
                return dialog
            if target_type == "chat" and peer.get("chat_id") == target_id:
                return dialog
            if target_type == "user" and peer.get("user_id") == target_id:
                return dialog

        return None

    async def get_peer_dialog(
        self,
        session_id: str,
        peer_info: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Fetch dialog information for specific peer"""

        input_peer = peer_info.get("input_peer")
        if input_peer is None:
            return {"success": False, "error": "Missing input peer"}

        query = make_get_peer_dialogs_query(input_peer)
        response = await self.invoke_raw(session_id, query)

        if response.get("error"):
            logger.warning(f"GetPeerDialogs failed: {response.get('error')}")
        else:
            result_payload = response.get("result")
            dialog = self._find_matching_dialog(result_payload, peer_info)
            if dialog:
                return {
                    "success": True,
                    "dialog": dialog,
                    "unread_count": dialog.get("unread_count", 0),
                    "top_message": dialog.get("top_message"),
                    "read_inbox_max_id": dialog.get("read_inbox_max_id"),
                    "result": result_payload
                }

        # Fallback to GetDialogs (may return many entries but ensures coverage)
        dialogs_response = await self.get_dialogs(session_id, limit=100)
        fallback_payload = dialogs_response.get("result") if isinstance(dialogs_response, dict) else {}
        dialog = self._find_matching_dialog(fallback_payload, peer_info)
        if dialog:
            return {
                "success": True,
                "dialog": dialog,
                "unread_count": dialog.get("unread_count", 0),
                "top_message": dialog.get("top_message"),
                "read_inbox_max_id": dialog.get("read_inbox_max_id"),
                "result": fallback_payload
            }

        return {"success": False, "error": "Dialog not found", "result": fallback_payload}

    async def get_chat_history(
        self,
        session_id: str,
        peer_info: Dict[str, Any],
        limit: int = 20
    ) -> Dict[str, Any]:
        """Fetch chat history using raw GetHistory TL method"""

        input_peer = peer_info.get("input_peer")
        if input_peer is None:
            return {"success": False, "error": "Missing input peer"}

        query = make_get_history_query(
            peer=input_peer,
            limit=limit
        )

        return await self.invoke_raw(session_id, query)

    async def mark_history_read(
        self,
        session_id: str,
        peer_info: Dict[str, Any],
        max_id: int
    ) -> Dict[str, Any]:
        """Mark chat history as read up to specified message id"""

        if max_id <= 0:
            return {"success": False, "error": "Invalid max_id"}

        input_peer = peer_info.get("input_peer")
        if input_peer is None:
            return {"success": False, "error": "Missing input peer"}

        query = make_read_history_query(
            peer=input_peer,
            max_id=max_id
        )

        return await self.invoke_raw(session_id, query)

    async def get_sponsored_messages(
        self,
        session_id: str,
        channel_username: str
    ) -> Dict[str, Any]:
        """
        Get official sponsored messages (ads) for a channel
        
        According to Telegram's custom client guidelines, this MUST be called
        when opening channels/bots for non-premium users to display official ads.
        
        Args:
            session_id: Telegram session UID
            channel_username: Channel username (e.g., @SecretAdTestChannel)
            
        Returns:
            API response with sponsored messages or empty if premium/no ads
        """
        from telegram_tl_helpers import make_resolve_username_query, make_get_sponsored_messages_query, make_input_peer_channel
        
        # First, resolve username to get InputPeer
        resolve_query = make_resolve_username_query(channel_username)
        resolve_result = await self.invoke_raw(session_id, resolve_query)
        
        if resolve_result.get("error") or not resolve_result.get("success"):
            logger.warning(f"Failed to resolve {channel_username}: {resolve_result.get('error')}")
            return resolve_result
        
        # Extract peer info from resolved result
        result = resolve_result.get("result", {})
        peer = result.get("peer")
        chats = result.get("chats", [])
        
        if not peer or not chats:
            logger.warning(f"No peer/chats found for {channel_username}")
            return {"error": "Failed to resolve channel"}
        
        # Find the channel in chats to get channel_id and access_hash
        channel_id = None
        access_hash = None
        
        for chat in chats:
            chat_type = chat.get("_", "")
            # Check for both "Channel" and "types.Channel"
            if "Channel" in chat_type:
                channel_id = chat.get("id")
                access_hash = chat.get("access_hash")
                logger.debug(f"Found channel: id={channel_id}, access_hash={access_hash}")
                break
        
        if not channel_id or not access_hash:
            logger.warning(f"Could not extract channel_id/access_hash for {channel_username}")
            return {"error": "Failed to get channel info"}
        
        # Create InputPeerChannel
        input_peer_channel = make_input_peer_channel(channel_id, access_hash)
        
        # Get sponsored messages
        sponsored_query = make_get_sponsored_messages_query(input_peer_channel)
        
        logger.info(f"🎯 Requesting sponsored messages for {channel_username}")
        
        sponsored_result = await self.invoke_raw(session_id, sponsored_query)
        
        if sponsored_result.get("success"):
            logger.info(f"✅ Got sponsored messages response for {channel_username}")
        
        return sponsored_result
    
    async def view_sponsored_message(
        self,
        session_id: str,
        random_id: bytes
    ) -> Dict[str, Any]:
        """
        Mark sponsored message as viewed
        
        Should be called when the ad is fully visible on screen.
        
        Args:
            session_id: Telegram session UID
            random_id: Random ID from SponsoredMessage
            
        Returns:
            API response
        """
        from telegram_tl_helpers import make_view_sponsored_message_query
        
        query = make_view_sponsored_message_query(random_id)
        logger.debug(f"Marking sponsored message as viewed")
        
        return await self.invoke_raw(session_id, query)
    
    async def click_sponsored_message(
        self,
        session_id: str,
        random_id: bytes,
        media: bool = False,
        fullscreen: bool = False
    ) -> Dict[str, Any]:
        """
        Mark sponsored message as clicked
        
        Args:
            session_id: Telegram session UID
            random_id: Random ID from SponsoredMessage
            media: True if clicking on media
            fullscreen: True if video in fullscreen
            
        Returns:
            API response
        """
        from telegram_tl_helpers import make_click_sponsored_message_query
        
        query = make_click_sponsored_message_query(random_id, media, fullscreen)
        logger.debug(f"Marking sponsored message as clicked (media={media}, fullscreen={fullscreen})")

        return await self.invoke_raw(session_id, query)

    async def import_contact(
        self,
        session_id: str,
        phone: str,
        first_name: str,
        last_name: str = ""
    ) -> Dict[str, Any]:
        """
        Import a contact by phone number to get access_hash for DM.

        This is required before sending DMs to users who are not in contacts.
        The returned user object will contain the access_hash needed for messaging.

        Args:
            session_id: Telegram session UID
            phone: Phone number with country code (e.g., "+79123456789")
            first_name: First name for the contact
            last_name: Last name for the contact (optional)

        Returns:
            API response with imported contact info including user_id and access_hash
        """
        query = make_import_contacts_query(phone, first_name, last_name)

        logger.info(f"Importing contact {phone} for session {session_id}")

        result = await self.invoke_raw(session_id, query)

        if result.get("error"):
            logger.error(f"Failed to import contact {phone}: {result.get('error')}")
            return result

        # Extract user info from response
        response_result = result.get("result", {})
        users = response_result.get("users", [])
        imported = response_result.get("imported", [])

        if users:
            user = users[0]
            logger.info(
                f"Imported contact: user_id={user.get('id')}, "
                f"access_hash={user.get('access_hash')}"
            )
            return {
                "success": True,
                "user_id": user.get("id"),
                "access_hash": user.get("access_hash"),
                "user": user,
                "imported": len(imported) > 0,
                "result": response_result
            }

        logger.warning(f"No users returned for contact {phone}")
        return {"success": False, "error": "No users found", "result": response_result}

    async def send_dm_to_user(
        self,
        session_id: str,
        user_id: int,
        access_hash: int,
        message: str,
        silent: bool = True
    ) -> Dict[str, Any]:
        """
        Send a direct message to a user using raw TL method.

        Requires user_id and access_hash which can be obtained via import_contact().

        Args:
            session_id: Telegram session UID
            user_id: Target user's Telegram ID
            access_hash: Target user's access hash
            message: Message text
            silent: Send silently (no notification)

        Returns:
            API response with sent message info
        """
        # Create InputPeerUser with access_hash
        input_peer = make_input_peer_user(user_id, access_hash)

        # Create SendMessage query
        query = make_send_message_query(
            peer=input_peer,
            message=message,
            silent=silent
        )

        logger.info(f"Sending DM to user {user_id} from session {session_id}")

        result = await self.invoke_raw(session_id, query)

        if result.get("error"):
            logger.error(f"Failed to send DM: {result.get('error')}")
            return result

        logger.info(f"DM sent successfully to user {user_id}")
        return {"success": True, "result": result.get("result")}

    async def get_own_phone_number(self, session_id: str) -> Optional[str]:
        """
        Get the actual phone number of a session from Telegram API.

        This is useful because local database may have stale phone numbers.

        Args:
            session_id: Telegram session UID

        Returns:
            Phone number string (without +) or None if not found
        """
        from telegram_tl_helpers import make_get_full_user_query

        query = make_get_full_user_query()
        result = await self.invoke_raw(session_id, query)

        if result.get("error"):
            logger.error(f"Failed to get own user info for {session_id}: {result.get('error')}")
            return None

        response_result = result.get("result", {})
        users = response_result.get("users", [])

        if users:
            phone = users[0].get("phone")
            if phone:
                # Ensure it has + prefix
                if not phone.startswith("+"):
                    phone = "+" + phone
                return phone

        logger.warning(f"Could not get phone for session {session_id}")
        return None

    async def create_group(
        self,
        session_id: str,
        title: str,
        users: list = None
    ) -> Dict[str, Any]:
        """
        Create a new basic group chat.

        Args:
            session_id: Telegram session UID of the creator
            title: Group title
            users: List of InputUser objects to add (can be empty)

        Returns:
            API response with chat_id and invite_link
        """
        query = make_create_chat_query(title=title, users=users or [])

        logger.info(f"Creating group '{title}' for session {session_id}")

        result = await self.invoke_raw(session_id, query)

        if result.get("error"):
            logger.error(f"Failed to create group: {result.get('error')}")
            return result

        # Extract chat_id from response
        # Response structure can vary:
        # - Old API: result -> chats[]
        # - New API (types.messages.InvitedUsers): result -> updates -> chats[]
        response_result = result.get("result", {})

        # Try direct chats first (older API)
        chats = response_result.get("chats", [])

        # If not found, check inside updates (newer API)
        if not chats:
            updates = response_result.get("updates", {})
            chats = updates.get("chats", [])

        if not chats:
            logger.error("No chats in create group response")
            logger.debug(f"Response keys: {response_result.keys() if isinstance(response_result, dict) else 'not dict'}")
            return {"error": "No chats in response", "result": response_result}

        chat = chats[0]
        chat_id = chat.get("id")

        if not chat_id:
            logger.error("No chat_id in create group response")
            return {"error": "No chat_id in response", "result": response_result}

        logger.info(f"Created group '{title}' with chat_id={chat_id}")

        # Export invite link
        invite_link = None
        try:
            invite_result = await self.export_chat_invite(session_id, chat_id)
            if invite_result.get("success"):
                invite_link = invite_result.get("invite_link")
        except Exception as e:
            logger.warning(f"Failed to export invite link: {e}")

        return {
            "success": True,
            "chat_id": chat_id,
            "invite_link": invite_link,
            "chat": chat,
            "result": response_result
        }

    async def export_chat_invite(
        self,
        session_id: str,
        chat_id: int
    ) -> Dict[str, Any]:
        """
        Export invite link for a chat.

        Args:
            session_id: Telegram session UID
            chat_id: Chat ID

        Returns:
            API response with invite_link
        """
        input_peer = make_input_peer_chat(chat_id)
        query = make_export_chat_invite_query(peer=input_peer)

        logger.info(f"Exporting invite link for chat {chat_id}")

        result = await self.invoke_raw(session_id, query)

        if result.get("error"):
            logger.error(f"Failed to export invite link: {result.get('error')}")
            return result

        response_result = result.get("result", {})
        invite_link = response_result.get("link")

        if invite_link:
            logger.info(f"Exported invite link: {invite_link}")
            return {"success": True, "invite_link": invite_link, "result": response_result}

        logger.warning("No invite link in response")
        return {"success": False, "error": "No link in response", "result": response_result}

    async def add_user_to_chat(
        self,
        session_id: str,
        chat_id: int,
        user_id: int,
        access_hash: int,
        fwd_limit: int = 0
    ) -> Dict[str, Any]:
        """
        Add a user to a basic group chat.

        Args:
            session_id: Telegram session UID
            chat_id: Chat ID
            user_id: User ID to add
            access_hash: User's access hash
            fwd_limit: Number of last messages to forward

        Returns:
            API response
        """
        query = make_add_chat_user_query(
            chat_id=chat_id,
            user_id=user_id,
            access_hash=access_hash,
            fwd_limit=fwd_limit
        )

        logger.info(f"Adding user {user_id} to chat {chat_id}")

        result = await self.invoke_raw(session_id, query)

        if result.get("error"):
            logger.error(f"Failed to add user to chat: {result.get('error')}")
            return result

        logger.info(f"Added user {user_id} to chat {chat_id}")
        return {"success": True, "result": result.get("result")}

    async def send_message_to_group(
        self,
        session_id: str,
        chat_id: int,
        text: str,
        silent: bool = True
    ) -> Dict[str, Any]:
        """
        Send a message to a group chat using raw TL method.

        Args:
            session_id: Telegram session UID
            chat_id: Chat ID (integer, not string)
            text: Message text
            silent: Send silently (no notification)

        Returns:
            API response with message_id
        """
        input_peer = make_input_peer_chat(chat_id)
        query = make_send_message_query(
            peer=input_peer,
            message=text,
            silent=silent
        )

        logger.info(f"Sending group message to chat {chat_id} for session {session_id}")

        result = await self.invoke_raw(session_id, query)

        if result.get("error"):
            logger.error(f"Failed to send group message: {result.get('error')}")
            return result

        # Extract message_id from response
        response_result = result.get("result", {})
        message_id = None

        # Try to get message_id from updates
        updates = response_result.get("updates", [])
        for update in updates:
            if update.get("_") == "types.UpdateMessageID":
                message_id = update.get("id")
                break

        logger.info(f"Group message sent, message_id={message_id}")
        return {"success": True, "message_id": message_id, "result": response_result}

    async def send_reply(
        self,
        session_id: str,
        peer_info: Dict[str, Any],
        text: str,
        reply_to_msg_id: int | None = None,
        request_id: str | None = None,
    ) -> Dict[str, Any]:
        """Send one context-grounded public reply; no dialogue automation."""
        input_peer = peer_info.get("input_peer")
        if input_peer is None:
            return {"error": "Missing input peer"}
        query = (
            "pylogram.raw.functions.messages.SendMessage("
            f"peer={input_peer!r}, message={text!r}, reply_to_msg_id={reply_to_msg_id!r})"
        )
        result = await self.invoke_raw(session_id, query, request_id=request_id)
        if result.get("error"):
            return result
        payload = result.get("result", result)
        message_id = None
        if isinstance(payload, dict):
            updates = payload.get("updates", [])
            for update in updates:
                if update.get("_") == "types.UpdateMessageID":
                    message_id = update.get("id")
                    break
            message_id = message_id or payload.get("id")
        return {"success": True, "message_id": message_id, "result": payload}

    async def leave_chat(self, session_id: str, peer_info: Dict[str, Any], request_id: str | None = None) -> Dict[str, Any]:
        """Leave an existing target channel after a policy decision."""
        input_peer = peer_info.get("input_peer")
        if input_peer is None:
            return {"error": "Missing input peer"}
        query = f"pylogram.raw.functions.channels.LeaveChannel(channel={input_peer!r})"
        result = await self.invoke_raw(session_id, query, request_id=request_id)
        return result if result.get("error") else {"success": True, "result": result.get("result", result)}

    async def vote_poll(
        self,
        session_id: str,
        peer_info: Dict[str, Any],
        message_id: int,
        option: str,
        request_id: str | None = None,
    ) -> Dict[str, Any]:
        """Vote once in an existing public poll with an explicit option."""
        input_peer = peer_info.get("input_peer")
        if input_peer is None:
            return {"error": "Missing input peer"}
        query = (
            "pylogram.raw.functions.messages.SendVote("
            f"peer={input_peer!r}, msg_id={message_id}, options=[{option.encode()!r}])"
        )
        result = await self.invoke_raw(session_id, query, request_id=request_id)
        return result if result.get("error") else {"success": True, "result": result.get("result", result)}

    async def press_bot_button(
        self,
        session_id: str,
        peer_info: Dict[str, Any],
        message_id: int,
        data: str,
        request_id: str | None = None,
    ) -> Dict[str, Any]:
        """Invoke one whitelisted non-dialogue bot button callback."""
        input_peer = peer_info.get("input_peer")
        if input_peer is None:
            return {"error": "Missing input peer"}
        query = (
            "pylogram.raw.functions.messages.GetBotCallbackAnswer("
            f"peer={input_peer!r}, msg_id={message_id}, data={data.encode()!r})"
        )
        result = await self.invoke_raw(session_id, query, request_id=request_id)
        return result if result.get("error") else {"success": True, "result": result.get("result", result)}

