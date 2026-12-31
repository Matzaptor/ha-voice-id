# Voice ID engine

Turns a few seconds of speech into a list of numbers that identifies the voice. It keeps
nothing: no audio, no voice profiles, no access log. Profiles stay in Home Assistant.

1. Set an **API key** (at least 16 characters) in the add-on configuration and start it.
2. Add the **Voice ID** integration and enter:
   - address: `http://<hostname>:8600`, where the hostname is shown on the add-on page
     (`local-voice-id-engine` for a local add-on);
   - the same API key.

To use the engine from another machine publish port 8600 in the network settings. Outside your
own network put it behind HTTPS: the audio of every command travels to it.
