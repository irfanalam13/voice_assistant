import asyncio
import secrets

from dbus_next.aio import MessageBus
from dbus_next import Message, Variant


PORTAL_DESTINATION = "org.freedesktop.portal.Desktop"
PORTAL_PATH = "/org/freedesktop/portal/desktop"


async def _wait_for_request(bus: MessageBus, request_path: str, timeout: float = 60):
    loop = asyncio.get_running_loop()
    future = loop.create_future()

    def handler(message):
        if (
            message.interface == "org.freedesktop.portal.Request"
            and message.path == request_path
            and message.member == "Response"
        ):
            if not future.done():
                future.set_result(message)

    bus.add_message_handler(handler)
    await bus.call(
        Message(
            destination="org.freedesktop.DBus",
            path="/org/freedesktop/DBus",
            interface="org.freedesktop.DBus",
            member="AddMatch",
            signature="s",
            body=[
                (
                    "type='signal',"
                    "interface='org.freedesktop.portal.Request',"
                    "member='Response',"
                    f"path='{request_path}'"
                )
            ],
        )
    )
    try:
        return await asyncio.wait_for(future, timeout)
    finally:
        bus.remove_message_handler(handler)


async def portal_screenshot_async(interactive: bool = False) -> dict:
    bus = await MessageBus().connect()
    token = f"irru_screenshot_{secrets.token_hex(8)}"
    options = {
        "handle_token": Variant("s", token),
        "interactive": Variant("b", interactive),
    }
    try:
        reply = await bus.call(
            Message(
                destination=PORTAL_DESTINATION,
                path=PORTAL_PATH,
                interface="org.freedesktop.portal.Screenshot",
                member="Screenshot",
                signature="sa{sv}",
                body=["", options],
            )
        )
        if reply.error_name:
            return {"success": False, "message": reply.error_name}
        request_path = reply.body[0]
        response = await _wait_for_request(bus, request_path)
        response_code = response.body[0]
        results = response.body[1]
        if response_code != 0:
            return {
                "success": False,
                "message": "Portal screenshot permission was denied or cancelled.",
            }
        uri = results.get("uri")
        if isinstance(uri, Variant):
            uri = uri.value
        if not isinstance(uri, str):
            return {"success": False, "message": "Portal returned no screenshot URI."}
        return {"success": True, "uri": uri}
    except TimeoutError:
        return {"success": False, "message": "Portal screenshot request timed out."}
    finally:
        bus.disconnect()


def portal_screenshot(interactive: bool = False) -> dict:
    return asyncio.run(portal_screenshot_async(interactive))
