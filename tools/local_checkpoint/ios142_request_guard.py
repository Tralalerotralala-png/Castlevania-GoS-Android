"""Fail closed before any build/cache work on the iOS 1.4.2 research provider."""
PROFILE = "ios-1.4.2"
IDENTITY = {
    "donor_archive_sha256": "2bafcaf1ca09d48361f18076ea13f8131e72953d8c2c6c5fa32839042a2939eb",
    "framework_sha256": "f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb",
    "metadata_sha256": "d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250",
}


def require_ios142(request):
    if request.get("profile_id") != PROFILE:
        raise ValueError("Explicit iOS 1.4.2 iOS 1.4.2 donor profile required")
    for field, expected in IDENTITY.items():
        if request.get(field) != expected:
            raise ValueError(f"Unapproved iOS 1.4.2 identity: {field}")
    return PROFILE


def bind_source(source):
    """Replace only the exact donor-selection boundary; refuse source drift."""
    old = '    profile_id = req.get("profile_id", "ios-1.4.1-build93")'
    new = '    from ios142_request_guard import require_ios142\n    profile_id = require_ios142(req)'
    if source.count(old) != 1:
        raise ValueError("Recheck the canonical donor-selection boundary")
    return source.replace(old, new, 1)
