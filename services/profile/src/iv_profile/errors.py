"""Errors the service layer raises. `main.py` turns each into its HTTP status."""

from __future__ import annotations


class DomainError(Exception):
    status = 400


class NotFound(DomainError):
    status = 404


class Conflict(DomainError):
    status = 409


class Unauthorized(DomainError):
    status = 401


class Invalid(DomainError):
    status = 422


class Unavailable(DomainError):
    status = 503
