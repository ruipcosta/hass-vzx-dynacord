# Bundle the protocol client for now, extract it to PyPI later

Becoming a core integration is a goal, and core requires the protocol client to be a separate library on PyPI. Publishing that library needs authorization we do not have yet, so the Open Interface client ships inside the integration, which the Marketplace allows. To keep extraction cheap, the client must not import Home Assistant or anything else from the integration.
