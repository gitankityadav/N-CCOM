# Care Compass — protected Nurse + IoT baseline

This project keeps the current Nurse Command Center implementation and restores the QR-enabled patient IoT simulator from the repository's original QR baseline commit.

## Protected workflows
- Nurse Command Center and its existing patient assignment, risk, intervention, therapy, mobility, leave, and patient-message workflows.
- IoT Device Simulator with a patient-specific QR code and `/patient?patient_id=...` mobile URL.
- Phone-to-FastAPI-to-PostgreSQL alert flow, including assigned-nurse routing and acknowledgement status.
- Original TCS logo asset in the login and application header.

## Head Nurse (Emily Carter)
- Employee ID: `0001`
- Password: stored only as an Argon2id hash in the git-ignored local account file (see docs/authentication.md).
- Head Nurse access is limited to Head Nurse Command, Patient Command, Nurse Mobility, and Leave & Coverage.
- Head Nurse can review all patients, all nurses, availability/on-leave status, and all leave/coverage requests.
- No logistics, shipments, or supply-chain access is granted.

## Setup
1. If the root `.env` does not exist, copy `.env.example` to `.env`; keep all runtime configuration in that file.
2. Configure `FRONTEND_HOST`, `FRONTEND_PORT`, and, when needed, `VITE_QR_LAN_HOST` for phone access.
3. Install frontend dependencies with `npm install` and recreate the backend environment from `backend/requirements.txt` if needed.
4. Do not commit `.env` or put secrets in `VITE_*` values.

When opening the simulator through localhost for phone access, set `VITE_QR_LAN_HOST` in the root `.env` to the laptop's current LAN IPv4 address. Source changes are not needed when that address changes.
