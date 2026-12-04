"""Fail closed before any build/cache work for the pinned iOS 1.4.2 donor."""
PROFILE = "ios-1.4.2"
FRAMEWORK_SHA256S = (
    "f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb",
    "7405318fbf7dd777b55243f4ca513020230edd60ccc907dee3d6d2d084f6c528",
)
IDENTITY = {
    "donor_archive_sha256": "2bafcaf1ca09d48361f18076ea13f8131e72953d8c2c6c5fa32839042a2939eb",
    "metadata_sha256": "d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250",
}


def require_ios142(request):
    if request.get("profile_id") != PROFILE:
        raise ValueError("Explicit iOS 1.4.2 donor profile required")
    if request.get("framework_sha256") not in FRAMEWORK_SHA256S:
        raise ValueError("Unapproved iOS 1.4.2 framework identity")
    for field, expected in IDENTITY.items():
        if request.get(field) != expected:
            raise ValueError(f"Unapproved iOS 1.4.2 identity: {field}")
    return PROFILE


def validate_request_source(source):
    """Require the iOS 1.4.2 guard to be called by a provider entry point."""
    if not isinstance(source, str) or "require_ios142" not in source:
        raise ValueError("iOS 1.4.2 identity guard is not wired into the provider")
    return source
