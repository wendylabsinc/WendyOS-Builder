
# Set the '/var/log' location, i.e. either on persistent storage
# of on volatile filesystem.
# By default, it uses the volatile storage.
WENDYOS_PERSIST_JOURNAL_LOGS ?= "0"

# Turn the value into an override we can key off of
OVERRIDES:append = ":journal_persist-${@'on' if d.getVar('WENDYOS_PERSIST_JOURNAL_LOGS') == '1' else 'off'}"
