from slack_sdk import WebClient  # type: ignore
from slack_sdk.errors import SlackApiError  # type: ignore
from structlog import get_logger

from features.incident.core.adapters import google_docs as incident_documents
from integrations.sentinel import log_to_sentinel
from modules.incident import schedule_retro

logger = get_logger()


def is_incident_channel(client: WebClient, channel_id: str, notify: bool = True) -> tuple[bool, bool]:
    """Check if the channel is an incident channel."""
    is_incident = False
    is_dev_incident = False
    try:
        channel_info = client.conversations_info(channel=channel_id)
        if channel_info.get("ok"):
            channel: dict = channel_info.get("channel", {})
            name: str = channel.get("name", "")
            is_member = channel.get("is_member")
            is_archived = channel.get("is_archived")
            is_incident = name.startswith("incident-")
            is_dev_incident = name.startswith("incident-dev-")
            if is_incident and not is_archived and not is_member:
                response = client.conversations_join(channel=channel_id)
                if not response.get("ok"):
                    raise SlackApiError("Error joining the channel", response)
        else:
            raise SlackApiError("Error getting the channel info", channel_info)
    except SlackApiError as e:
        logger.error(
            "incident_channel_info_error",
            channel=channel_id,
            error=str(e),
        )
        raise e
    if notify and not is_incident:
        client.chat_postMessage(
            channel=channel_id,
            text="This channel is not an incident channel. Please use this command in an incident channel.",
        )
    return is_incident, is_dev_incident


def get_incident_document_id(client, channel_id):
    """
    Retrieve the incident report document ID from the incident channel.

    This function fetches the list of bookmarks for the specified channel
    and looks for a bookmark titled "Incident report". If found, it extracts
    the Google Docs document ID from the bookmark link.

    Parameters:
    - client: The client instance used to interact with the API.
    - channel_id: The ID of the channel to fetch bookmarks from.

    Returns:
    - document_id: The ID of the Google Docs incident report document, or an
      empty string if no such document is found.
    """
    document_id = ""
    response = client.bookmarks_list(channel_id=channel_id)
    if response["ok"]:
        for item in range(len(response["bookmarks"])):
            if response["bookmarks"][item]["title"] == "Incident report":
                document_id = incident_documents.extract_google_doc_id(response["bookmarks"][item]["link"])
                if document_id == "":
                    logger.error(
                        "incident_document_bookmark_not_found",
                        channel=channel_id,
                        error="No bookmark link for the incident document found",
                    )
    return document_id


def archive_channel_action(client: WebClient, body, ack, respond):
    """Answer the stale notice's ignore and schedule_retro buttons.

    The archive button is incident.response's (TASK-145.8.5.3, the archive_channel
    alias scoped to the archive value); ignore moves in TASK-145.9.2 and
    schedule_retro in TASK-145.10.
    """
    ack()
    channel_id = body["channel"]["id"]
    action = body["actions"][0]["value"]
    channel_name = body["channel"]["name"]
    user = body["user"]["id"]

    # get the current chanel id and name and make up the body with those 2 values
    channel_info = {
        "channel_id": channel_id,
        "channel_name": channel_name,
        "user_id": user,
    }

    if action == "ignore":
        msg = f"<@{user}> has delayed scheduling and archiving this channel for 14 days."
        client.chat_update(channel=channel_id, text=msg, ts=body["message_ts"], attachments=[])
        log_to_sentinel("incident_channel_archive_delayed", body)
    elif action == "schedule_retro":
        channel_info["trigger_id"] = body["trigger_id"]
        schedule_retro.open_incident_retro_modal(client, channel_info, ack)
        # log the event to sentinel
        log_to_sentinel("incident_retro_scheduled", body)
