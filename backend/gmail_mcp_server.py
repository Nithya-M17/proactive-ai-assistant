from mcp.server.fastmcp import FastMCP

from backend.gmail_service import get_recent_emails, read_email as read_gmail_message

mcp = FastMCP("proactive-assistant-gmail")


@mcp.tool()
def list_recent_emails(limit: int = 10) -> list[dict]:
    """List recent Gmail messages with sender, subject, date, and snippet."""
    return get_recent_emails(limit=limit)


@mcp.tool()
def read_email(email_id: str) -> dict:
    """Read the plain-text content and metadata of one Gmail message."""
    return read_gmail_message(email_id)


if __name__ == "__main__":
    mcp.run(transport="stdio")
