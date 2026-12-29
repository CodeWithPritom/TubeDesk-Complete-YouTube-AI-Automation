import json
import logging
import os
from pathlib import Path
from typing import Dict, Any, Optional, List, Tuple, Callable

from config import (
    YOUTUBE_SCOPES,
    CLIENT_SECRETS_FILE,
    YOUTUBE_TOKEN_FILE,
    DEFAULT_YOUTUBE_CATEGORY_ID,
)
from core.channel_workspace import (
    ensure_channel_workspaces,
    load_token_payload,
    read_active_channel_id,
    save_token_payload,
    set_active_channel,
    token_path,
)
from core.secret_store import migrate_plaintext_token
from core.youtube_oauth import credentials_from_payload, resolve_client_secrets

logger = logging.getLogger("tubedesk.youtube")

try:
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    from googleapiclient.errors import HttpError
    HAS_GOOGLE_API = True
except ImportError:
    HAS_GOOGLE_API = False
    Credentials = None  # type: ignore
    HttpError = Exception  # type: ignore


def _synthetic_field_rejected(err: Exception) -> bool:
    text = str(err).lower()
    status = getattr(getattr(err, "resp", None), "status", None)
    if status not in (400, "400") and "400" not in text:
        return False
    return "containssyntheticmedia" in text.replace("_", "") or "invalid" in text


class UploadNotConfirmedError(PermissionError):
    """Raised when upload_video is invoked without explicit user_confirmed=True."""


class YouTubeUploader:
    def __init__(
        self,
        client_secrets_file: str = CLIENT_SECRETS_FILE,
        token_file: str = YOUTUBE_TOKEN_FILE
    ):
        self.client_secrets_file = client_secrets_file
        self.token_file = token_file
        self.credentials: Optional[Any] = None
        self.service: Optional[Any] = None
        self._bound_channel_id: str = ""

    def reset_service(self) -> None:
        self.credentials = None
        self.service = None
        self._bound_channel_id = ""

    def _active_id(self) -> str:
        ensure_channel_workspaces()
        return read_active_channel_id()

    def _maybe_migrate_legacy_token(self, channel_id: str) -> None:
        dest = token_path(channel_id)
        if dest.is_file():
            return
        legacy = Path(self.token_file) if self.token_file else Path(YOUTUBE_TOKEN_FILE)
        if legacy.is_file():
            migrate_plaintext_token(legacy, dest)
            payload = load_token_payload(channel_id) or {}
            if payload and not payload.get("auth_mode"):
                payload["auth_mode"] = "byo_oauth"
                save_token_payload(payload, channel_id)

    def _persist_credentials(self, creds: Any, channel_id: str, auth_mode: str) -> None:
        try:
            payload = json.loads(creds.to_json())
        except Exception:
            payload = {
                "token": getattr(creds, "token", None),
                "refresh_token": getattr(creds, "refresh_token", None),
                "token_uri": getattr(creds, "token_uri", None),
                "client_id": getattr(creds, "client_id", None),
                "client_secret": getattr(creds, "client_secret", None),
                "scopes": list(getattr(creds, "scopes", None) or []),
            }
            expiry = getattr(creds, "expiry", None)
            if expiry is not None:
                payload["expiry"] = expiry.strftime("%Y-%m-%dT%H:%M:%SZ")
        payload["auth_mode"] = auth_mode
        save_token_payload(payload, channel_id)

    def authenticate(
        self,
        manual_secrets_path: Optional[str] = None,
        silent_only: bool = False
    ) -> Tuple[bool, str]:
        """
        Authenticates with YouTube Data API v3 using OAuth 2.0.

        Loads the active channel workspace token.dpapi. Cloud OAuth tokens refresh
        through TubeDesk Cloud. BYO tokens use the creator client_secrets.json.
        """
        if not HAS_GOOGLE_API:
            return False, "Google API libraries not installed. Please run: pip install -r requirements.txt"

        channel_id = self._active_id()
        if self.service is not None and self._bound_channel_id and self._bound_channel_id != channel_id:
            self.reset_service()

        secrets_path = resolve_client_secrets(manual_secrets_path or self.client_secrets_file)
        self.client_secrets_file = secrets_path
        self._maybe_migrate_legacy_token(channel_id)

        creds = None
        payload = load_token_payload(channel_id)
        auth_mode = str((payload or {}).get("auth_mode") or "byo_oauth")

        if payload:
            try:
                creds = credentials_from_payload(payload, channel_id)
                if (
                    creds
                    and auth_mode != "cloud_oauth"
                    and hasattr(creds, "has_scopes")
                    and not creds.has_scopes(YOUTUBE_SCOPES)
                ):
                    creds = None
            except Exception:
                creds = None

        if creds and getattr(creds, "expired", False) and getattr(creds, "refresh_token", None):
            try:
                creds.refresh(Request())
                self._persist_credentials(creds, channel_id, auth_mode)
            except Exception:
                creds = None

        if not creds or not getattr(creds, "valid", False):
            if silent_only:
                return False, "No valid cached token found."

            if auth_mode == "cloud_oauth":
                return False, "Cloud YouTube session expired. Reconnect with 1-Click Connect."

            if not os.path.exists(secrets_path):
                return False, (
                    f"OAuth Client Secret file '{secrets_path}' not found.\n"
                    "Use 1-Click Connect, import client_secrets.json, or Export Publish Pack."
                )

            try:
                flow = InstalledAppFlow.from_client_secrets_file(
                    secrets_path,
                    scopes=YOUTUBE_SCOPES
                )
                creds = flow.run_local_server(host="127.0.0.1", port=0, prompt="consent")
            except Exception as e:
                return False, f"OAuth Authorization failed: {str(e)}"

            if creds and creds.valid:
                try:
                    temp_service = build("youtube", "v3", credentials=creds)
                    info_resp = temp_service.channels().list(part="snippet", mine=True).execute()
                    items = info_resp.get("items") or []
                    if items:
                        new_id = str(items[0].get("id") or channel_id)
                        from core.youtube_oauth import persist_byo_credentials
                        persist_byo_credentials(
                            json.loads(creds.to_json()),
                            {
                                "id": new_id,
                                "title": (items[0].get("snippet") or {}).get("title") or "",
                                "custom_url": (items[0].get("snippet") or {}).get("customUrl") or "",
                                "avatar": (((items[0].get("snippet") or {}).get("thumbnails") or {}).get("default") or {}).get("url") or "",
                            },
                        )
                        channel_id = new_id
                    else:
                        self._persist_credentials(creds, channel_id, "byo_oauth")
                except Exception:
                    self._persist_credentials(creds, channel_id, "byo_oauth")
                    set_active_channel(channel_id)

        self.credentials = creds
        try:
            self.service = build("youtube", "v3", credentials=self.credentials)
            self._bound_channel_id = channel_id
            return True, "YouTube Authentication successful!"
        except Exception as e:
            return False, f"Failed to initialize YouTube service: {str(e)}"

    def get_channel_info(self, silent_only: bool = True) -> Dict[str, Any]:
        """
        Fetches connected YouTube Channel profile and status.
        Uses silent authentication by default to prevent blocking main UI thread.
        """
        channel_id = self._active_id()
        if self.service is not None and self._bound_channel_id and self._bound_channel_id != channel_id:
            self.reset_service()
        if self.service is None:
            ok, _ = self.authenticate(silent_only=silent_only)
            if not ok or self.service is None:
                return {"connected": False, "title": "Not Connected", "id": "", "avatar": ""}

        try:
            response = self.service.channels().list(
                part="snippet,statistics",
                mine=True
            ).execute()

            items = response.get("items", [])
            if not items:
                return {"connected": False, "title": "No Channel Found", "id": "", "avatar": ""}

            item = items[0]
            snippet = item.get("snippet", {})
            stats = item.get("statistics", {})

            return {
                "connected": True,
                "title": snippet.get("title", "My YouTube Channel"),
                "custom_url": snippet.get("customUrl", ""),
                "id": item.get("id", ""),
                "subscriber_count": stats.get("subscriberCount", "0"),
                "video_count": stats.get("videoCount", "0"),
                "avatar": snippet.get("thumbnails", {}).get("default", {}).get("url", "")
            }
        except Exception as e:
            return {"connected": False, "title": "Error checking channel", "error": str(e)}

    def get_user_playlists(self) -> List[Dict[str, Any]]:
        """
        Fetches all playlists created on the authenticated user's YouTube channel.
        """
        if self.service is None:
            ok, _ = self.authenticate(silent_only=True)
            if not ok or self.service is None:
                return []

        try:
            playlists = []
            next_page_token = None
            while True:
                response = self.service.playlists().list(
                    part="snippet,contentDetails",
                    mine=True,
                    maxResults=50,
                    pageToken=next_page_token
                ).execute()

                for item in response.get("items", []):
                    snippet = item.get("snippet", {})
                    content_details = item.get("contentDetails", {})
                    playlists.append({
                        "id": item.get("id", ""),
                        "title": snippet.get("title", "Untitled Playlist"),
                        "description": snippet.get("description", ""),
                        "item_count": content_details.get("itemCount", 0),
                        "thumbnail": snippet.get("thumbnails", {}).get("default", {}).get("url", "")
                    })

                next_page_token = response.get("nextPageToken")
                if not next_page_token:
                    break

            return playlists
        except Exception as e:
            print(f"[Warning] Failed to fetch channel playlists: {e}")
            return []

    def add_video_to_playlist(self, video_id: str, playlist_id: str) -> Tuple[bool, str]:
        """
        Inserts an uploaded video into the specified YouTube channel playlist.
        Returns (success: bool, error_message: str).
        """
        if not video_id or not playlist_id:
            return False, "Missing video ID or playlist ID"

        if not self.service:
            ok, msg = self.authenticate(silent_only=True)
            if not ok or self.service is None:
                return False, f"Not authenticated: {msg}"

        try:
            self.service.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": playlist_id,
                        "resourceId": {
                            "kind": "youtube#video",
                            "videoId": video_id
                        }
                    }
                }
            ).execute()
            return True, ""
        except Exception as e:
            err_msg = str(e)
            print(f"[Warning] Failed to insert video {video_id} into playlist {playlist_id}: {err_msg}")
            return False, err_msg

    def create_playlist(
        self,
        title: str,
        description: str = "",
        privacy_status: str = "private"
    ) -> Optional[Dict[str, Any]]:
        """
        Creates a new playlist on the authenticated YouTube channel.
        """
        if not self.service:
            ok, _ = self.authenticate(silent_only=True)
            if not ok or self.service is None:
                return None

        privacy = (privacy_status or "private").lower()
        if privacy not in ("private", "unlisted", "public"):
            privacy = "private"

        try:
            response = self.service.playlists().insert(
                part="snippet,status",
                body={
                    "snippet": {
                        "title": title[:150],
                        "description": description[:5000]
                    },
                    "status": {
                        "privacyStatus": privacy
                    }
                }
            ).execute()

            snippet = response.get("snippet", {})
            return {
                "id": response.get("id", ""),
                "title": snippet.get("title", title),
                "item_count": 0
            }
        except Exception as e:
            print(f"[Warning] Failed to create playlist: {e}")
            return None

    def _insert_video(self, body: Dict[str, Any], media: Any) -> Dict[str, Any]:
        insert_request = self.service.videos().insert(
            part="snippet,status",
            body=body,
            media_body=media
        )
        return insert_request

    def upload_video(
        self,
        video_path: str,
        title: str,
        description: str,
        tags: Optional[List[str]] = None,
        category_id: str = DEFAULT_YOUTUBE_CATEGORY_ID,
        privacy_status: str = "private",
        publish_at_iso: Optional[str] = None,
        made_for_kids: bool = False,
        thumbnail_path: Optional[str] = None,
        playlist_id: Optional[str] = None,
        progress_callback: Optional[Callable[[float, str], None]] = None,
        check_cancel: Optional[Callable[[], bool]] = None,
        contains_synthetic_media: bool = False,
        default_language: Optional[str] = None,
        captions_path: Optional[str] = None,
        caption_language: Optional[str] = None,
        upload_captions: bool = False,
        user_confirmed: bool = False,
    ) -> Dict[str, Any]:
        """
        Uploads a video to YouTube with resumable chunking, applies full SEO metadata,
        sets custom AI thumbnail, adds to target playlist, and schedules release if requested.

        SAFETY: ``user_confirmed=True`` is mandatory so no rogue/background path can upload silently.
        """
        if not user_confirmed:
            raise UploadNotConfirmedError(
                "YouTube upload blocked: explicit user confirmation (user_confirmed=True) is required."
            )
        if not os.path.exists(video_path):
            raise FileNotFoundError(f"Video file not found: {video_path}")

        channel_id = self._active_id()
        logger.info(
            "Confirmed YouTube upload starting: title=%r privacy=%s schedule=%s channel_id=%s",
            str(title or "")[:80],
            str(privacy_status or "private"),
            str(publish_at_iso or "none"),
            str(channel_id or ""),
        )
        if self.service is not None and self._bound_channel_id and self._bound_channel_id != channel_id:
            self.reset_service()
        if self.service is None:
            ok, msg = self.authenticate()
            if not ok:
                raise RuntimeError(msg)

        # Normalize tags
        if isinstance(tags, str):
            tag_list = [t.strip() for t in tags.split(",") if t.strip()]
        elif isinstance(tags, list):
            tag_list = [str(t).strip() for t in tags if str(t).strip()]
        else:
            tag_list = []

        snippet: Dict[str, Any] = {
            "title": title[:100],
            "description": description[:5000],
            "tags": tag_list[:50],
            "categoryId": str(category_id),
        }
        if default_language:
            snippet["defaultLanguage"] = default_language
            snippet["defaultAudioLanguage"] = default_language

        body: Dict[str, Any] = {
            "snippet": snippet,
            "status": {
                "selfDeclaredMadeForKids": bool(made_for_kids),
            }
        }
        send_synthetic = bool(contains_synthetic_media)
        if send_synthetic:
            body["status"]["containsSyntheticMedia"] = True

        if publish_at_iso and privacy_status.lower() in ("scheduled", "private"):
            body["status"]["privacyStatus"] = "private"
            body["status"]["publishAt"] = publish_at_iso
        elif privacy_status.lower() == "scheduled" and not publish_at_iso:
            body["status"]["privacyStatus"] = "private"
        else:
            effective_privacy = privacy_status.lower()
            if effective_privacy == "scheduled":
                effective_privacy = "private"
            if effective_privacy not in ("private", "unlisted", "public"):
                effective_privacy = "private"
            body["status"]["privacyStatus"] = effective_privacy

        media = MediaFileUpload(
            video_path,
            mimetype="video/*",
            chunksize=5 * 1024 * 1024,
            resumable=True
        )

        if progress_callback:
            progress_callback(0.05, f"Initiating YouTube upload for '{Path(video_path).name}'...")

        def _run_insert(insert_body: Dict[str, Any]) -> Dict[str, Any]:
            insert_request = self.service.videos().insert(
                part="snippet,status",
                body=insert_body,
                media_body=media
            )
            response_inner = None
            while response_inner is None:
                if check_cancel and check_cancel():
                    raise InterruptedError("YouTube upload cancelled by user.")
                status, response_inner = insert_request.next_chunk()
                if status and progress_callback:
                    pct = status.progress()
                    progress_callback(pct * 0.85, f"Uploading video: {int(pct * 100)}%...")
            return response_inner

        try:
            response = _run_insert(body)
        except Exception as err:
            if send_synthetic and _synthetic_field_rejected(err):
                logger.warning(
                    "YouTube rejected containsSyntheticMedia; retrying upload without that field."
                )
                body["status"].pop("containsSyntheticMedia", None)
                media = MediaFileUpload(
                    video_path,
                    mimetype="video/*",
                    chunksize=5 * 1024 * 1024,
                    resumable=True
                )
                response = _run_insert(body)
            else:
                raise

        video_id = response.get("id", "")
        video_url = f"https://youtu.be/{video_id}"

        if progress_callback:
            progress_callback(0.88, f"Video uploaded successfully (ID: {video_id})! Setting thumbnail...")

        thumbnail_set = False
        if thumbnail_path and os.path.exists(thumbnail_path) and video_id:
            try:
                thumb_media = MediaFileUpload(thumbnail_path, mimetype="image/jpeg")
                self.service.thumbnails().set(
                    videoId=video_id,
                    media_body=thumb_media
                ).execute()
                thumbnail_set = True
                if progress_callback:
                    progress_callback(0.94, "Custom AI Thumbnail uploaded successfully!")
            except Exception as e:
                print(f"[Warning] Failed to set custom thumbnail: {e}")

        playlist_added = False
        playlist_error = ""
        if playlist_id and video_id:
            if progress_callback:
                progress_callback(0.96, "Adding video to selected YouTube playlist...")
            playlist_added, playlist_error = self.add_video_to_playlist(video_id, playlist_id)

        captions_uploaded = False
        captions_error = ""
        if upload_captions and captions_path and video_id and os.path.exists(captions_path):
            if progress_callback:
                progress_callback(0.98, "Uploading captions track (uses ~400 quota units)...")
            try:
                captions_uploaded = self.upload_captions(
                    video_id,
                    captions_path,
                    language=caption_language,
                )
            except Exception as cap_err:
                captions_error = str(cap_err)
                logger.warning("YouTube captions upload failed: %s", cap_err)

        if progress_callback:
            progress_callback(1.0, f"Publishing completed! Live at: {video_url}")

        return {
            "success": True,
            "video_id": video_id,
            "video_url": video_url,
            "title": title,
            "privacy_status": privacy_status,
            "publish_at": publish_at_iso,
            "thumbnail_uploaded": thumbnail_set,
            "playlist_id": playlist_id,
            "playlist_added": playlist_added,
            "playlist_error": playlist_error,
            "captions_uploaded": captions_uploaded,
            "captions_error": captions_error,
        }

    def upload_captions(
        self,
        video_id: str,
        captions_path: str,
        language: Optional[str] = None,
        name: str = "TubeDesk captions",
    ) -> bool:
        from core.subtitle_exporter import normalize_caption_language

        if self.service is None:
            raise RuntimeError("YouTube service is not authenticated.")
        if not video_id or not captions_path or not os.path.exists(captions_path):
            raise FileNotFoundError("Caption file is missing.")
        lang = normalize_caption_language(language)
        body = {
            "snippet": {
                "videoId": video_id,
                "language": lang,
                "name": name,
                "isDraft": False,
            }
        }
        media = MediaFileUpload(captions_path, mimetype="application/octet-stream", resumable=False)
        self.service.captions().insert(part="snippet", body=body, media_body=media).execute()
        return True
