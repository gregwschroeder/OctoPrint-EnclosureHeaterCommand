# coding=utf-8
from __future__ import absolute_import
import octoprint.plugin
import octoprint.util
import requests
import json

class EnclosureHeaterCommandPlugin(octoprint.plugin.StartupPlugin,
                                   octoprint.plugin.SettingsPlugin,
                                   octoprint.plugin.TemplatePlugin):

    def __init__(self):
        self._chamber_actual = 0.0
        self._chamber_target = 0.0
        self._timer = None
        # Hardcoded URL for polling status (getter)
        self._api_get_url = "http://fileserver5.gws.localnet:1880/api/v1/enclosureheater/getparams"

    def on_after_startup(self):
        self._logger.info("Enclosure Heater Command Plugin started")
        
        # Start the background timer to poll the API every 5.0 seconds
        self._timer = octoprint.util.RepeatedTimer(5.0, self._poll_chamber_api)
        self._timer.start()

    def _poll_chamber_api(self):
        """Background task to fetch temperature from Node-RED"""
        try:
            r = requests.get(self._api_get_url, timeout=2)
            if r.status_code == 200:
                data = r.json()
                # Parse the values from your JSON structure
                # "tempsensor" is the current temp, "setpoint" is target
                self._chamber_actual = float(data.get("tempsensor", 0))
                self._chamber_target = float(data.get("setpoint", 0))
        except Exception:
            # If API fails, just ignore and keep old values to avoid graph spikes
            pass

    def callback_temperatures_received(self, comm, parsed_temps):
        """Hook to inject chamber temps into OctoPrint's data stream"""
        # parsed_temps format: {'tool0': (actual, target), 'bed': (actual, target), ...}
        
        # Inject our chamber data: (Actual, Target)
        # This will make the "Chamber" line appear on the OctoPrint graph
        parsed_temps["chamber"] = (self._chamber_actual, self._chamber_target)
        return parsed_temps

    def on_atcommand_queuing(self, comm, phase, command, parameters, tags=None, *args, **kwargs):
        # Process only during the queuing phase.
        if phase != "queuing":
            return
        # Only process commands that start with ENCLOSUREHEATER.
        if not command.startswith("ENCLOSUREHEATER"):
            return

        self._logger.info("Enclosure Heater @ command detected in queuing phase: %s with parameters: %s", command, parameters)
        payload = None

        if command == "ENCLOSUREHEATER-ON":
            payload = {"HeaterArmed": True}
            # If parameters begin with "T", assume it's a temperature.
            if parameters.strip().upper().startswith("T"):
                try:
                    temp_value = float(parameters.strip()[1:])
                    payload["setpoint"] = int(temp_value)
                except ValueError:
                    self._logger.error("Invalid temperature value in parameters: %s", parameters)
        elif command == "ENCLOSUREHEATER-OFF":
            payload = {"HeaterArmed": False}
        elif command == "ENCLOSUREHEATER-SET":
            try:
                payload = json.loads(parameters)
            except Exception as e:
                self._logger.error("Error parsing JSON for ENCLOSUREHEATER-SET: %s", e)
                payload = None
        else:
            self._logger.warn("Unknown ENCLOSUREHEATER command: %s", command)

        if payload is not None:
            # Retrieve the API URL from settings, or use our default.
            api_url = self._settings.get(["api_url"]) or "http://fileserver5.gws.localnet:1880/api/v1/enclosureheater/setparams"
            self._logger.info("Sending API request to %s with payload: %s", api_url, payload)
            try:
                response = requests.post(api_url, json=payload, timeout=5)
                self._logger.info("API response: %s %s", response.status_code, response.text)
            except Exception as e:
                self._logger.error("Error sending API request: %s", e)
        return

    def get_settings_defaults(self):
        return {
            "api_url": "http://fileserver5.gws.localnet:1880/api/v1/enclosureheater/setparams"
        }

    def get_template_configs(self):
        return [dict(type="settings", custom_bindings=False)]

    def get_update_information(self):
        return {
            "enclosureheatercommand": {
                "displayName": "Enclosure Heater Command Plugin",
                "displayVersion": self._plugin_version,
                "type": "github_release",
                "user": "gregwschroeder",
                "repo": "https://github.com/gregwschroeder/OctoPrint-EnclosureHeaterCommand",
                "current": self._plugin_version,
                "pip": "https://github.com/gregwschroeder/OctoPrint-EnclosureHeaterCommand/archive/{target_version}.zip"
            }
        }

__plugin_name__ = "Enclosure Heater Command Plugin"
__plugin_pythoncompat__ = ">=2.7,<4"
__plugin_implementation__ = EnclosureHeaterCommandPlugin()

# Register our hooks
__plugin_hooks__ = {
    # 1. Intercept @ commands (Priority -100 so it runs early)
    "octoprint.comm.protocol.atcommand.queuing": (__plugin_implementation__.on_atcommand_queuing, -100),
    
    # 2. Inject temperatures into the graph
    "octoprint.comm.protocol.temperatures.received": __plugin_implementation__.callback_temperatures_received
}