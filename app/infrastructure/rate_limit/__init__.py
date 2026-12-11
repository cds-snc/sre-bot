"""Rate-limiter store: the Valkey adapter and in-memory fake of contracts.security.RateLimiter, and their settings.

The host builds the limiter (server/services.py); nothing else imports these
implementations.
"""
