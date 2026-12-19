"""Start the volume-backed private dashboard without loading model dependencies."""

import os
import pwd
import uvicorn

if __name__ == "__main__":
    if os.getuid() == 0:
        user = pwd.getpwnam("reviewer")
        os.chown("/app/data", user.pw_uid, user.pw_gid)
        os.setgroups([])
        os.setgid(user.pw_gid)
        os.setuid(user.pw_uid)
    uvicorn.run(
        "src.api.app:app",
        host="0.0.0.0",  # nosec B104 - Railway ingress requires a container-wide listener
        port=int(os.getenv("PORT", "8000")),
        forwarded_allow_ips="*",
    )
