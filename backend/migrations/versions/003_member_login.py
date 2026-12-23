"""Named household login.

Member rows already have pin_hash / password_hash from 002. This migration
adds a unique display-name index so the login picker stays unambiguous.
Credential hashes are filled by bootstrap (legacy APP_PASSWORD → Admin)
or by adults setting PIN/password on members.
"""

VERSION = 3
NAME = 'member_login'


def upgrade(cursor):
    cursor.execute('''
        CREATE UNIQUE INDEX IF NOT EXISTS idx_members_name_nocase
        ON members(name COLLATE NOCASE)
    ''')
