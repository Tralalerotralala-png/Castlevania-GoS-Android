# G3 iOS 1.4.1 build 93 — authenticated input body handoff (indirect call BLOCKED)

Historical build-93 evidence. Reuse the input behavior and validation method in the [iOS 1.4.2 parity plan](../BUILDING.md#active-work-restore-141-behavior-in-142); do not reuse the binary offsets, hashes or addresses as iOS 1.4.2 inputs.

Owner: **Code Recomp**. Gate: **G3**. Consumers: **Runtime Port** (ABI validation), then **Unity Runtime** (only after G1/G2). This is a *nonproprietary contract of evidence and missing inputs*, not an executable original-code translation.

## Source lock and provenance
- Original: iOS 1.4.1 build 93; Unity 2020.3.30f1; IL2CPP metadata v27.
- **Authenticated privately (2026-11-22)** UnityFramework SHA-256: `8bf42e69297c290bc84426228f63e50630a4d9fea387b6bd50ed22679fa49a15`.
- **Authenticated privately (2026-11-22)** global-metadata.dat SHA-256: `3a29db46bffaef7b897c6d564a2b11e43a42510ba5b48d4910cb4353fae1cb02`.
- Both hashes were privately rechecked against the owner's exact original iOS build 93, with metadata header v27. Original game binaries/metadata are available only as private inputs, **not in GitHub**. Never substitute macOS 1.4.2 offsets.
- Prior evidence source: private Run 39 `ios141_verified_closure.json`, archived three-method named graph SHA-256 `b0ce4cab98076e2782f07a5786a14e9efe886a6353c449c51b77586b43953f0f`. **New private verification on 2026-11-22:** all three listed method body SHA-256 hashes MATCH the authentic UnityFramework, mapped via Mach-O LC_SEGMENT_64; the instruction at `0x11d5a70` decodes to the expected `BR x3` opcode. This validates static identity but does not authenticate a runtime indirect target, receiver/vtable, helper signature or transitive closure.

## Bounded candidate chain (unslid original iOS VM addresses; NOT host pointers)
| Method | MethodDef | start / exclusive end | inherited body SHA-256 | signature evidence |
| --- | --- | --- | --- | --- |
| `ButtonHandler_SimpleButton.OnPointerDown` | `0x06000a58` | `0x11d5f38 / 0x11d5f3c` | `74ff26183673fedb845ae93363c2cb873d063b1cc8d0748ba4517ab506f826a3` | instance; one managed `eventData` parameter (metadata type index 28364); return type index 32154 |
| `ButtonHandler.SetDownState` | `0x06000a51` | `0x11d5988 / 0x11d59f4` | `c70bbea8e87b7addd5f932d8136e3df8d49428179d386bca4ce85c6cf8575243` | instance; zero managed parameters; return type index 32154 |
| `CrossPlatformInputManager.SetButtonDown` | `0x06000a6d` | `0x11d59f4 / 0x11d5a78` | `5b6940a77c0a978db2c562c9e7948218d158f40f4d6b60f02407dc83487526c2` | static; one managed `name` parameter (metadata type index 30500); return type index 32154 |

Inherited edges: `B 0x11d5f38 → 0x11d5988`, `B 0x11d59f0 → 0x11d59f4`. The unresolved indirect dispatch is `BR x3` at `0x11d5a70`. Five runtime-import callsites were reported in the private manifest; their *native signatures and helper identities are NOT established*. This is **not** a closed executable transitive graph.

## Typed boundary contract (intentionally separate from native IL2CPP ABI)
```c
#include <stddef.h>
#include <stdint.h>
/* Opaque guest values, never dereference as host addresses. */
typedef uint64_t ios141_guest_va_t;
typedef struct {
    ios141_guest_va_t base;
    const uint8_t *bytes; /* synthetic fixture only */
    size_t length;
} ios141_guest_region;
typedef enum {
    IOS141_ABI_UNVERIFIED = 0,
    IOS141_ABI_SOURCE_AUTHENTICATED = 1,
    IOS141_ABI_RECEIVER_CAPTURE_AUTHENTICATED = 2,
    IOS141_ABI_RUNTIME_VALIDATED = 3
} ios141_evidence_level;
typedef struct {
    ios141_guest_va_t branch_site; /* 0x11d5a70, unslid */
    ios141_guest_va_t receiver;
    ios141_guest_va_t vtable;
    ios141_guest_va_t observed_x3;
    ios141_guest_va_t slot_code;   /* captured vtable + 0x1c8 */
    ios141_guest_va_t slot_method; /* captured vtable + 0x1d0 */
    ios141_guest_va_t method_info;
    uint64_t image_slide;
} ios141_dispatch_observation;
```
These types specify **handoff serialization**, not original IL2CPP entrypoint prototypes. No function pointer may be called on the basis of this struct alone. Original ARM64 x0–x7/stack arguments, x8 indirect result, caller/callee-saved registers, return convention, object/MethodInfo layouts, string lifetime, exception path, GC rooting, and thread affinity must be recovered and tested against authenticated originals and a real compatible runtime. Metadata parameter counts are not native signature proofs.

## Minimum missing private input (one owner action)
Source custodian: original authenticated binaries/metadata are **now privately available**. Remaining required input: one authentic receiver/vtable/register observation at `BR x3` (`x3`, receiver, vtable, vtable code slot `+0x1c8`, method slot `+0x1d0`, MethodInfo, ASLR slide, and capture provenance). Hash both files locally against the expected values before analysis; do **not** attach binaries, snapshots containing secrets, instruction dumps, or extracted native code to GitHub. If capture is impossible, explicitly retain G3 BLOCKED.

## Acceptance and precise consumer sequence
1. **Code Recomp**: source identity, the three method body hashes and `BR x3` opcode have been privately verified. NEXT resolve `x3` to a bounded authenticated function start using a real receiver/vtable snapshot, enumerate its necessary callees, then derive/test exact native prototypes and branches. Deliver a revised manifest with evidence classes and a source-locked 2–5-function bridge; negative tests reject source mismatch, invalid slot, unresolved import, and wrong receiver.
2. **Runtime Port**: verify IL2CPP v27 invocation ABI, object/string/MethodInfo representation, import identities and prototypes, exception/GC/thread semantics against authenticated runtime; supply a callable header/adapter with failing tests for null/stale/unrooted objects and wrong thread. No guessed helper pointers.
3. **Unity Runtime**: consume adapter only in an actual licensed Unity 2020.3.30f1 Android host after G1/G2. Record exact APK hash and real device log evidence before claiming execution.

## Reproducible private source check
Run this **locally only** with owned original files, not in GitHub Actions. The source-independent verifier emits status and known hashes, never source bytes:

```bash
python3 tools/verify_ios141_source_contract.py \
  --unityframework /private/path/UnityFramework \
  --metadata /private/path/global-metadata.dat
```

Synthetic parser/fail-closed tests: `python3 -m unittest discover -s tests -p 'test_ios141_source_contract.py' -v`.

## Current evidence / gate decision
**PRIVATE STATIC SOURCE PASS (2026-11-22):** exact original UnityFramework and IL2CPP v27 metadata authenticated; three method body spans match inherited SHA-256 values, and `BR x3` opcode at 0x11d5a70 is verified. **G3 EXECUTABLE CALL BLOCKED** until the dynamic receiver/vtable, indirect code pointer, MethodInfo, native ABI and imports are genuinely established and run under a compatible port; static validation cannot resolve them by itself. The latest owner-reported Android checkpoint is maintained in the [README](../README.md#baseline-and-current-work); those full-game results do not independently verify this isolated ABI pilot. No original code, instructions, binaries, or assets uploaded to GitHub.

## Update — authenticated metadata resolves virtual slot 9 (2026-11-22)

**New PRIVATE STATIC G3 PASS, still NOT executed on Android.** Using the exact
source SHA-locked UnityFramework and IL2CPP v27 metadata, the static dispatch
path at 0x11d5a4c..0x11d5a70 and original v27 method/vtable definitions
have now been cross-checked:

- The host method reads CrossPlatformInputManager's static_fields at
  Il2CppClass + 0xb8, then its first static field, activeInput.
- The active input object supplies its klass; the method pointer and
  accompanying metadata pointer are loaded from klass + 0x1c8 and +0x1d0,
  then the pointer is tail-branched through x3.
- The managed base method VirtualInput.SetButtonDown has **virtual slot 9**,
  and its two concrete implementations each override slot 9:
  MobileInput.SetButtonDown (token 0x06000acd) and
  StandaloneInput.SetButtonDown (token 0x06000ae0).
  The authenticated original metadata's encoded-vtable entry at that slot
  resolves to the matching method-definition index for each concrete class.
- At 16 bytes per VirtualInvokeData, klass + 0x1c8 and slot 9 imply a
  klass + 0x138 virtual-table base for this exact original image. This is a
  cross-check/inference, not permission to dereference Android class
  pointers with the iOS layout.

**What remains unresolved:** which concrete class is actually assigned to
activeInput in the iOS runtime, the runtime object/klass pointer and
MethodInfo value, its actual code address, requisite callee/import signatures,
IL2CPP object/GC lifetime/exception/thread constraints, and whether an Android
reimplementation of the necessary subsystem executes. Static candidates do not
establish those facts. **G3 remains BLOCKED for executable integration.**

Safe reproducible verification (PRIVATE LOCAL files only):

    python3 tools/verify_ios141_virtual_slot.py --unityframework /private/path/UnityFramework --metadata /private/path/global-metadata.dat

CI exercises synthetic fail-closed fixtures only:

    python3 -m unittest discover -s tests -p 'test_ios141_virtual_slot.py' -v

Never pass private IPA/UnityFramework/global-metadata.dat to GitHub Actions.
Next priority: source-grounded construction/assignment path for activeInput,
then authenticated runtime receiver/MethodInfo and typed native ABI; do not
mistake the vtable-method metadata identity for a captured function address.

## Update — authenticated firstpass CodeGenModule code addresses (2026-11-22)

**New private static source verification:** in the same pinned iOS original,
the firstpass code-generation module is uniquely linked by its
Assembly-CSharp-firstpass.dll identifier. Its method-pointer table contains
6,981 entries, equal to the exact metadata image's contiguous method-definition
count. The module location and pointer table were cross-checked against the
three previously validated method start VAs:

- ButtonHandler.SetDownState -> 0x11d5988
- ButtonHandler_SimpleButton.OnPointerDown -> 0x11d5f38
- CrossPlatformInputManager.SetButtonDown -> 0x11d59f4

The concrete virtual slot 9 candidates now have source-verified, unslid
**iOS static function addresses**:
- MobileInput.SetButtonDown (0x06000acd) -> 0x1291520.
- StandaloneInput.SetButtonDown (0x06000ae0) -> 0x12e7050.
- The abstract VirtualInput.SetButtonDown has no original code pointer.

This resolves **candidate code identities**, not the runtime receiver or which
candidate is selected by activeInput; it is not an Android executable artifact.
These iOS addresses must NEVER be treated as Android native pointers and the
functions' transitive dependencies/ABI are not yet established. G3 original
method execution remains BLOCKED.

Private local reproduction (inputs stay off GitHub):

    python3 tools/verify_ios141_codegen_module.py --unityframework /private/path/UnityFramework --metadata /private/path/global-metadata.dat

CI runs synthetic fail-closed module-table and metadata-image tests only:
    python3 -m unittest discover -s tests -p 'test_ios141_codegen_module.py' -v

Next work: privately source-authenticate the concrete activeInput assignment
and the required implementation's callee/import signatures; then implement a
small typed Android-side adapter with GC/ownership/thread safety and real
physical-device validation, without porting the iOS Mach-O executable itself.

## Update — source-verified original activeInput startup default and switch (2026-11-22)

**NEW PRIVATE STATIC PASS; not a runtime capture.** Private reassembly of the
user-owned original iOS 1.4.1 build93 IPA reconfirmed exact pinned UnityFramework
and global-metadata.dat SHA256. The original Assembly-CSharp-firstpass codegen
table resolves CrossPlatformInputManager's static initializer (method
0x06000a5c, original unslid VA 0x11e50cc) and SwitchActiveInputMethod
(method 0x06000a5e, VA 0x11e5254). Source hashes, control-flow witnesses,
constructor calls, and the original metadata field ordering cross-check:

- The initializer constructs **MobileInput** (constructor VA 0x1291cf0) and
  **StandaloneInput** (constructor VA 0x12e72f8) and stores them in
  static fields `s_TouchInput` and `s_HardwareInput` respectively.
- It then copies **s_TouchInput (MobileInput)** into the first static field
  `activeInput`. **Original startup default: MobileInput.**
- The original metadata defines the named enum **ActiveInputMethod.Hardware = 0** and **ActiveInputMethod.Touch = 1** (verified against actual v27 field default constants, not assumed).
- SwitchActiveInputMethod accepts value **0 -> StandaloneInput** and
  **1 -> MobileInput**; other values return without changing activeInput.
  Both cases share the same target store to the first static field.
- A bounded scan for *direct ARM64 BL* to the switch method within the
  original file-backed __TEXT segment found no direct callsites; **this is not
  proof the method is never called** (e.g. indirect/reflection call paths).
- Original static initializer body SHA256:
  `1a1cbf86e5e49624979ecc08b14fb6af9bbb7918ea965a7ce46ba57e21ec7a1a`
  (228 bytes); SwitchActiveInputMethod SHA256:
  `b75082d278b6cb31756bfa873ffb327031673118c358c055b37a50a36c6721e3`
  (184 bytes). No original executable instructions copied to GitHub.

Read-only **PRIVATE LOCAL** reproduction:

    python3 tools/verify_ios141_active_input.py --unityframework /private/UnityFramework --metadata /private/global-metadata.dat

Only **22** synthetic instruction/metadata fixtures (including enum value/order corruption) are run in GitHub CI:

    python3 -m unittest discover -s tests -p 'test_ios141_active_input.py' -v

**What remains BLOCKED for G3:** which input object is active at any
particular runtime instant, IL2CPP instance/GC roots/MethodInfo/native ABI,
complete callee/import graph, and genuine Android game-method execution.
The above is strictly static code provenance, not a playable-game milestone.

## Update — original mobile-button registration chain statically authenticated (2026-11-22)

The PRIVATE original iOS 1.4.1 build93 source now verifies five named,
SHA-locked firstpass method bodies and **four direct branch edges** for the
mobile button dictionary registration route (original unslid iOS VAs):

- MobileInput.SetButtonDown -> MobileInput.AddButton (direct BL)
- MobileInput.AddButton -> VirtualButton..ctor (direct BL)
- MobileInput.AddButton -> CrossPlatformInputManager.RegisterVirtualButton (tail B)
- CrossPlatformInputManager.RegisterVirtualButton -> VirtualInput.RegisterVirtualButton (tail B)

The exact IL2CPP v27 type field order authenticates
**VirtualInput.m_VirtualButtons** as its named button-registry field, following
m_VirtualAxes. The source has more native helper callsites in
VirtualInput.RegisterVirtualButton, whose instantiated generic dictionary
signatures/imports have **not** been authenticated as a complete transitive
closure. A direct edge to that method does not establish a callable Android
IL2CPP object or a full dictionary implementation.

Reproducible source-only check (PRIVATE machine/Library inputs, never CI):

    python3 tools/verify_ios141_button_registry_graph.py --unityframework /private/UnityFramework --metadata /private/global-metadata.dat

Free CI runs only 10 synthetic metadata/ARM64 edge fixtures:

    python3 -m unittest discover -s tests -p 'test_ios141_button_registry_graph.py' -v

This finding informs the **independently designed G3 registry/JNI model** from
PR #32; it must NOT be described as an original managed VirtualInput instance.
The model and static original evidence remain strictly separate. The existing
ARM64 Android device verified Unity v1 input is unaffected. **G3 original game-method
execution remains BLOCKED; G4 gameplay NOT IMPLEMENTED.**

## Update — generated generic helper identities for VirtualInput.RegisterVirtualButton (2026-11-22)

**Private static source locked; G3 execution still BLOCKED.** In the exact
original iOS build93, the authenticated VirtualInput.RegisterVirtualButton
body contains two direct calls and one tail branch into generated generic
compiled code. The source-locked CodeRegistration generic method-pointer
table (75,988 entries), MetadataRegistration genericMethodFunctions table
(105,363 records), generated MethodSpecs (109,889 entries), and original v27
MethodDefinitions establish these **shared compiled helper associations**:

| Original direct branch site | Compiled iOS target (unslid) | Source-defined method association | Distinct MethodSpecs sharing that compiled address |
| --- | --- | --- | --- |
| 0x12f2014 (BL) | 0x2b7b0dc | System.Collections.Generic.Dictionary<T,U>.ContainsKey, MethodDef 0x06002fab | 17 total, including other generic/shared aliases |
| 0x12f2038 (BL) | 0x2b7ae58 | System.Collections.Generic.Dictionary<T,U>.Add, MethodDef 0x06002fa6 | 26 total, including other generic/shared aliases |
| 0x12f2078 (B) | 0x31e9aec | System.Collections.Generic.List<T>.Add, MethodDef 0x06003082 | 212 total sharing this compiled address |

The original C++ metadata initialization passes encoded method metadata
references into these generated wrappers. **Compiled pointer sharing is
not proof of the exact generic type instantiation at this callsite, the live
MethodInfo pointer, object ownership or native ABI.** In particular, the
ContainsKey and Dictionary.Add compiled addresses are associated with
additional generated MethodSpec definitions. The original method name
m_VirtualButtons is authenticated in the previous private input graph, but
our native C++ registry remains a separate source-independent MODEL, not
the game's managed dictionary.

Private-only reproduction (never run with the original source in CI):

    python3 tools/verify_ios141_generic_helpers.py --unityframework /private/path/UnityFramework --metadata /private/path/global-metadata.dat

Only synthetic metadata/registration fixtures are executed in free CI:

    python3 -m unittest discover -s tests -p 'test_ios141_generic_helpers.py' -v

Next task: source-authenticate the precise constructed Dictionary<string,
VirtualButton> / List<string> MethodInfo and invocation paths, then design a
typed ABI/managed lifecycle port with explicit GC roots and exception/thread
semantics. **No original iOS method executed on Android; G4 not implemented.**

## Update — original VirtualInput generic field storage verified privately (2026-11-22)

The exact original iOS v1.4.1 build93 UnityFramework SHA-256 and IL2CPP v27
metadata SHA-256 were rechecked privately. A read-only bounds-checked probe
resolves the source's MetadataRegistration.types pointer array, each field's
Il2CppType (GENERICINST), its Il2CppGenericClass, its Il2CppGenericInst,
generic argument array, and original TypeDefinitions. This independently
cross-checks the source's original declared managed types:

- VirtualInput.m_VirtualAxes (type index 6806): Dictionary<string, VirtualAxis>
- VirtualInput.m_VirtualButtons (type index 6808): Dictionary<string, VirtualButton>
- VirtualInput.m_AlwaysUseVirtual (type index 14126): List<string>

The source-locked registration has 56,791 type records at an original unslid
iOS address, verified privately; those are NOT Android live object pointers
and must never be called/dereferenced as such. A standalone source-independent
verifier lives at tools/verify_ios141_registry_storage.py; test fixtures in
tests/test_ios141_registry_storage.py are wholly synthetic and reject a forged
generic type, wrong field type index, invalid type registry size, invalid class
pointer, wrong generic arity and unpinned original hashes.

Local PRIVATE-only reproduction:

    python3 tools/verify_ios141_registry_storage.py --unityframework /private/UnityFramework --metadata /private/global-metadata.dat

GitHub CI executes only synthetic fixture tests. No private binary, original
metadata or Unity engine goes into CI or the repository. The C++ G3 button
registry model added in PR #32 is still a separately designed diagnostic;
it is NOT a managed Dictionary<string, VirtualButton> instance. No runtime
MethodInfo, GC root, concrete receiver or original game method has been
executed on Android. G3 execution remains BLOCKED; G4 gameplay not implemented.

## Update — original MobileInput DOWN/UP/EXIT direct lifecycle (2026-11-22)

**Private original static evidence; NOT Android original-method execution.**
Reassembled user-owned iOS 1.4.1 build93 files were freshly SHA-verified,
then three original named-button methods were checked against exact v27
MethodDefinition tokens, firstpass method-pointer entries and complete
bounded function-body SHA-256 hashes:

| Original method | Token | Original unslid iOS span | Body SHA-256 |
| --- | --- | --- | --- |
| MobileInput.SetButtonDown | 0x06000acd | 0x1291520–0x12915c4 | ddfb252b5bcadb6aea93fac286456b702f32fe45e26cb4a8bb03d13e8d230509 |
| MobileInput.SetButtonUp | 0x06000ace | 0x12915c4–0x1291668 | b741542364461789d105e865c098e566edbe8c8f217b62fefeca98f0acdcf231 |
| MobileInput.SetButtonExit | 0x06000acf | 0x1291668–0x129170c | 3b58bd9204d7f1ef271832b055148eb95342ee083be6d7c57b21c73630a07a91 |

For **each** method, four source-authenticated B/BL edges establish the
following *static* behavior: test named key using the shared generic
Dictionary.ContainsKey compiled helper; if absent call MobileInput.AddButton;
get the name-keyed value using the shared generic get_Item compiled helper;
tail-branch to VirtualButton.Pressed, VirtualButton.Released or
VirtualButton.Exit respectively. The original iOS methods also read their
VirtualButtons dictionary from instance field offset **+0x28**.

This establishes **12 direct branch witnesses** across DOWN/UP/EXIT, plus
the original three method identities and dictionary-field reads. Shared
generic compiled helper addresses do **not** identify an individual
MethodInfo runtime instance or prove complete native IL2CPP import closure.

PRIVATE local verification only (never upload either original input to CI):

    python3 tools/verify_ios141_mobile_button_lifecycle.py --unityframework /private/UnityFramework --metadata /private/global-metadata.dat

CI runs synthetic instruction/decode negatives only:

    python3 -m unittest discover -s tests -p 'test_ios141_mobile_button_lifecycle.py' -v

**G3 executable original game-method integration remains BLOCKED:** dynamic
managed receiver, GC-rooted instance/dictionary, exact helper type arguments,
managed MethodInfo and ABI, and execution on a physical Android Unity host
have not been demonstrated. G4 gameplay not implemented.

## Update — original v27 instantiated Dictionary MethodRefs (2026-11-22)

**New PRIVATE STATIC PASS (not runtime MethodInfo capture).** The exact pinned
iOS 1.4.1 build93 original, already SHA-verified for all three MobileInput
DOWN/UP/EXIT bodies and twelve branch edges, contains uninitialized IL2CPP
v27 MethodRef usage tokens at the two per-callsite metadata cells:

| Original metadata usage | v27 MethodSpec index | Original MethodDef | Instantiated class |
| --- | --- | --- | --- |
| ContainsKey, cell 0x4a7f810 | 24453 | Dictionary.ContainsKey (0x06002fab) | Dictionary<string, VirtualButton> |
| get_Item, cell 0x4a7f828 | 24456 | Dictionary.get_Item (0x06002fa4) | Dictionary<string, VirtualButton> |

The v27 uninitialized MethodRef encoding is `usage kind 6`, with the low
bit set before runtime initialization and the MethodSpec index shifted left
one. Both decoded MethodSpec entries identify **class generic instantiation
2174**, which was independently validated through the pinned original
metadata registration as two managed type arguments:
`System.String` and original class `VirtualButton` (TypeDefinition 7615).
All **six** original per-method sites for DOWN/UP/EXIT load their metadata
operand from the expected source cell (checked via AArch64 LDR register and
offset decoding, without embedding original instruction words).

This closes the **static exact generic type-instantiation ambiguity** that
remained after resolving the shared compiled ContainsKey/get_Item helper code
pointers: those shared function VAs alone were insufficient to identify
`Dictionary<string, VirtualButton>`. This new evidence **does not capture**
runtime-initialized MethodInfo values, live managed objects, GC rooting,
throws/exception semantics, or Android execution.

PRIVATE owner-only reproduction, never with binaries in CI:

    python3 tools/verify_ios141_mobile_methodrefs.py --unityframework /private/UnityFramework --metadata /private/global-metadata.dat

CI runs only six source-independent synthetic encoded-token and AArch64
operand tests:

    python3 -m unittest discover -s tests -p 'test_ios141_mobile_methodrefs.py' -v

G3 original game-method execution remains BLOCKED; G4 remains unimplemented.
