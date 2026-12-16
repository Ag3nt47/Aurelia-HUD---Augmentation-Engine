# Windows appointment sharing

Use .NET 10 on Windows to build and run `Aurelia.Hud.csproj`. Enable HUD from the system tray. In Notepad, put the cursor in an appointment with a person, address, date, and time. `Ctrl+Alt+Shift+F11` opens the local appointment preview. `Ctrl+Alt+Shift+F10` opens the sharing flow for that appointment.

Start the HUD with `AURELIA_CONSILIUM_PROVIDER_PATH` set to the absolute path of a trusted Consilium executable with `--aurelia-provider-stdio` support. Set `AURELIA_CONSILIUM_PROVIDER_SHA256` to the expected SHA-256 for that executable. The HUD checks the hash before launch. Local previews work without these settings and when the provider is unavailable.

The provider writes a newline-terminated JSON greeting containing `wire_version` (`1.0`) and `provider_instance_id` (a fresh UUID v4) before the HUD asks for consent. The HUD leaves provider input empty until the user selects **Share once** and a reread confirms the original Notepad document and appointment details. It sends a single newline-terminated JSON object with the [Wire Bus v1](../../wire/v1/README.md) request, decision, and delivery. The decision destination, delivery source, and provider delivery destination carry the session UUID. The HUD accepts the reply from the same session and displays the Calendar, Map, and Contact cards while the appointment is current.
