from homeassistant import config_entries

from .const import DOMAIN


class Flow(config_entries.ConfigFlow, domain=DOMAIN):
    async def async_step_import(self, data):
        return self.async_create_entry(title="e2e", data={})
