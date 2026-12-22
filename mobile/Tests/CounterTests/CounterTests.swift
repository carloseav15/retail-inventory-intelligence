import Foundation
import Testing

@testable import Counter

private func finished() -> Count {
  var value = Count()
  for _ in 0..<45 { value.tick() }
  return value
}

@Test func readAndResume() throws {
  let url = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
  defer { try? FileManager.default.removeItem(at: url) }
  var count = try Count.load(from: url)
  for _ in 0..<4 { count.tick() }
  try count.save(to: url)
  count = try Count.load(from: url)
  #expect(count.full.tags == [Tag(id: 1, hits: 4, peak: -63)])
  #expect(count.next == nil)
  #expect(throws: SyncError.self) { try count.full.csv() }
  for _ in 4..<27 { count.tick() }
  #expect(count.verified == 8)
  #expect(count.next == count.full)
  for _ in 0..<3 { count.tick() }
  #expect(count.verified == 8)
  count.tick()
  #expect(count.verified == 9)
  try Data("broken".utf8).write(to: url)
  #expect(throws: Error.self) { try Count.load(from: url) }
}

@Test func exactImports() throws {
  let count = finished()
  #expect(count.verified == 9)
  #expect(count.full.reads == 27)
  #expect(count.search.reads == 9)
  for s in [count.full, count.search] {
    let root = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
      .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
    let file = try Data(contentsOf: root.appending(path: "examples/\(s.round.rawValue).csv"))
    #expect(try s.csv() == file)
  }
}

@Test func rejectedReceipt() throws {
  var count = finished()
  let data = Data(
    #"{"status":"preview","store_id":1,"week_of":"2026-01-19","kind":"full","session_id":"DEMO-FULL-01","unique_tags":8,"total_reads":27}"#
      .utf8)
  let receipt = try JSONDecoder().decode(Receipt.self, from: data)
  #expect(throws: SyncError.self) { try count.confirm(receipt) }
  #expect(count.next == count.full)
}

@Test(.enabled(if: ProcessInfo.processInfo.environment["IQ_TEST_PORT"] != nil))
func liveRetry() async throws {
  let env = ProcessInfo.processInfo.environment
  let port = try #require(UInt16(env["IQ_TEST_PORT"] ?? ""))
  let token = try #require(env["IQ_TEST_KEY"])
  let url = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
  defer { try? FileManager.default.removeItem(at: url) }
  var count = finished()
  try count.save(to: url)
  await #expect(throws: SyncError.self) {
    try await upload(count.full, token: "invalid", port: port)
  }
  for session in [count.full, count.search] {
    let sent = try await upload(session, token: token, port: port)
    #expect(sent.status == "imported")
    // Simulate termination before the acknowledgement reached disk.
    count = try Count.load(from: url)
    let retry = try #require(count.next)
    let replay = try await upload(retry, token: token, port: port)
    #expect(replay.status == "unchanged")
    try count.confirm(replay)
    try count.save(to: url)
  }
  #expect(try Count.load(from: url).next == nil)
}
