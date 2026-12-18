// Captures what plays on one output device through a Core Audio process tap (macOS 14.2+)
// and writes it to stdout as mono 16 kHz float32. Usage: volvex-tap <output device name>
import AVFoundation
import CoreAudio
import Foundation

func fail(_ message: String, _ status: OSStatus = 0) -> Never {
    FileHandle.standardError.write("\(message) (OSStatus \(status))\n".data(using: .utf8)!)
    exit(1)
}

func check(_ status: OSStatus, _ what: String) {
    if status != noErr { fail("\(what) failed", status) }
}

func property<T>(_ object: AudioObjectID, _ selector: AudioObjectPropertySelector, _ value: inout T) {
    var address = AudioObjectPropertyAddress(
        mSelector: selector, mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain)
    var size = UInt32(MemoryLayout<T>.size)
    check(AudioObjectGetPropertyData(object, &address, 0, nil, &size, &value), "reading property")
}

guard CommandLine.arguments.count == 2 else { fail("usage: volvex-tap <output device name>") }

// macOS asks the app that launched us (a terminal, an IDE) for the audio-capture permission.
// Re-exec as our own responsible process so the permission belongs to this helper instead.
@_silgen_name("responsibility_spawnattrs_setdisclaim")
func setDisclaim(_ attr: UnsafeMutablePointer<posix_spawnattr_t?>, _ disclaim: Int32) -> Int32
if getenv("VOLVEX_TAP_DISCLAIMED") == nil {
    setenv("VOLVEX_TAP_DISCLAIMED", "1", 1)
    var attr: posix_spawnattr_t?
    posix_spawnattr_init(&attr)
    posix_spawnattr_setflags(&attr, Int16(POSIX_SPAWN_SETEXEC))
    _ = setDisclaim(&attr, 1)
    let argv = CommandLine.unsafeArgv
    let status = posix_spawn(nil, argv[0]!, nil, &attr, argv, environ)
    fail("re-exec failed", status)
}
// Found by name here: the caller's device ids can be stale right after devices come and go.
func outputDeviceUID(named name: String) -> String {
    var address = AudioObjectPropertyAddress(
        mSelector: kAudioHardwarePropertyDevices, mScope: kAudioObjectPropertyScopeGlobal,
        mElement: kAudioObjectPropertyElementMain)
    let system = AudioObjectID(kAudioObjectSystemObject)
    var size: UInt32 = 0
    check(AudioObjectGetPropertyDataSize(system, &address, 0, nil, &size), "listing devices")
    var devices = [AudioObjectID](repeating: 0, count: Int(size) / MemoryLayout<AudioObjectID>.size)
    check(AudioObjectGetPropertyData(system, &address, 0, nil, &size, &devices), "listing devices")
    for device in devices {
        var streams = AudioObjectPropertyAddress(
            mSelector: kAudioDevicePropertyStreams, mScope: kAudioObjectPropertyScopeOutput,
            mElement: kAudioObjectPropertyElementMain)
        var streamsSize: UInt32 = 0
        AudioObjectGetPropertyDataSize(device, &streams, 0, nil, &streamsSize)
        var deviceName: Unmanaged<CFString>?
        property(device, kAudioObjectPropertyName, &deviceName)
        if streamsSize > 0 && deviceName?.takeRetainedValue() as String? == name {
            var uid: Unmanaged<CFString>?
            property(device, kAudioDevicePropertyDeviceUID, &uid)
            return uid!.takeRetainedValue() as String
        }
    }
    fail("no output device named '\(name)'")
}
let deviceUID = outputDeviceUID(named: CommandLine.arguments[1])

let description = CATapDescription(
    excludingProcesses: [], deviceUID: deviceUID, stream: 0)
description.isPrivate = true
description.muteBehavior = .unmuted
var tap = AudioObjectID(kAudioObjectUnknown)
check(AudioHardwareCreateProcessTap(description, &tap), "creating the process tap")

var format = AudioStreamBasicDescription()
property(tap, kAudioTapPropertyFormat, &format)
guard let input = AVAudioFormat(streamDescription: &format),
    let output = AVAudioFormat(
        commonFormat: .pcmFormatFloat32, sampleRate: 16_000, channels: 1, interleaved: false),
    let converter = AVAudioConverter(from: input, to: output)
else { fail("unsupported tap format \(format)") }
converter.downmix = true

let aggregate: [String: Any] = [
    kAudioAggregateDeviceNameKey: "Volvex tap",
    kAudioAggregateDeviceUIDKey: UUID().uuidString,
    kAudioAggregateDeviceMainSubDeviceKey: deviceUID,
    kAudioAggregateDeviceIsPrivateKey: true,
    kAudioAggregateDeviceIsStackedKey: false,
    kAudioAggregateDeviceTapAutoStartKey: false,  // run in silence too, so utterances end
    kAudioAggregateDeviceSubDeviceListKey: [[kAudioSubDeviceUIDKey: deviceUID]],
    kAudioAggregateDeviceTapListKey: [
        [kAudioSubTapDriftCompensationKey: true, kAudioSubTapUIDKey: description.uuid.uuidString]
    ],
]
var aggregateID = AudioObjectID(kAudioObjectUnknown)
check(
    AudioHardwareCreateAggregateDevice(aggregate as CFDictionary, &aggregateID),
    "creating the aggregate device")

let stdout = FileHandle.standardOutput
var procID: AudioDeviceIOProcID?
check(
    AudioDeviceCreateIOProcIDWithBlock(&procID, aggregateID, nil) { _, inputData, _, _, _ in
        guard
            let source = AVAudioPCMBuffer(
                pcmFormat: input, bufferListNoCopy: inputData, deallocator: nil),
            let target = AVAudioPCMBuffer(
                pcmFormat: output,
                frameCapacity: AVAudioFrameCount(Double(source.frameLength) * 16_000 / input.sampleRate) + 16)
        else { return }
        var fed = false
        converter.convert(to: target, error: nil) { _, status in
            if fed {
                status.pointee = .noDataNow
                return nil
            }
            fed = true
            status.pointee = .haveData
            return source
        }
        if target.frameLength > 0 {
            let data = Data(bytes: target.floatChannelData![0], count: Int(target.frameLength) * 4)
            if (try? stdout.write(contentsOf: data)) == nil { cleanUp() }  // the reader went away
        }
    }, "creating the IO proc")
check(AudioDeviceStart(aggregateID, procID), "starting the tap")

func cleanUp() -> Never {
    AudioDeviceStop(aggregateID, procID)
    AudioDeviceDestroyIOProcID(aggregateID, procID!)
    AudioHardwareDestroyAggregateDevice(aggregateID)
    AudioHardwareDestroyProcessTap(tap)
    exit(0)
}
var signalSources: [DispatchSourceSignal] = []
for sig in [SIGTERM, SIGINT, SIGPIPE] {
    signal(sig, SIG_IGN)
    let source = DispatchSource.makeSignalSource(signal: sig)
    source.setEventHandler { cleanUp() }
    source.resume()
    signalSources.append(source)
}
dispatchMain()
