"""The Phase 2 HTTP front: one route on 127.0.0.1, in front of the engine and the fake providers.

Only ``app.py`` and ``serve.py`` import the HTTP library (SW-09). Importing this package, or any pure module
in it, does not import that library. Nothing here is deployed, and every provider is a fake.
"""
