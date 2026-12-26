"""Safe exceptions for MongoDB, authentication, API and CSV operations."""


class MongoConfigurationError(RuntimeError):
    """Raised when MongoDB or JWT configuration is incomplete or invalid."""


class MongoOperationError(RuntimeError):
    """Raised when a MongoDB operation fails."""


class AuthenticationError(RuntimeError):
    """Raised when credentials or tokens are invalid."""


class AuthorizationError(RuntimeError):
    """Raised when an authenticated user lacks permission."""


class APIError(RuntimeError):
    """Raised when the MarketPulse API returns an error."""


class CSVImportError(RuntimeError):
    """Raised when validating or importing a sales CSV fails."""
