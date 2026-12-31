# Security

Report vulnerabilities privately through **Security → Report a vulnerability** on GitHub, not in
a public issue. The latest release is the one that receives fixes.

## What Voice ID protects, and what it does not

- **A voice never authorises.** A recording or a similar voice can pass as somebody else. Use
  recognition to personalise, never to open doors, disarm alarms or grant permissions.
- A recognised speaker gets the conversation of that person. If another integration adds private
  data for recognised voices, an imitation of the voice can reach that data.
- The engine receives the audio of every spoken command. Use an API key, and HTTPS outside your
  own network.
- Voice profiles are biometric data. They are stored only in Home Assistant
  (`.storage/voice_id.profiles`, part of its backups), and deleted with the person or the
  integration. Audio is never stored.
- A person without a voice profile can register by talking, under their own name. An unknown
  voice can claim any such person: set the option to *Nobody* if you do not want that.
