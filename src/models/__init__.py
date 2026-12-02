"""ORM models mapped onto the tables defined in schema.sql."""

# User and Activity name each other through Registration, so both modules must be
# loaded before the mappers configure, whichever model a caller imports first. The
# order matters: each module only imports the ones listed before it.
from src.models import auth, media, organizations, activities  # noqa: F401, I001
