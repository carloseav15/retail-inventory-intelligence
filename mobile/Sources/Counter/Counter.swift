import Foundation

public enum Round: String, Codable, CaseIterable, Sendable {
  case full, search
  var id: String { "DEMO-\(rawValue.uppercased())-01" }

  // Ordered synthetic pulses. Weaker echoes exercise peak retention.
  var pulses: [(unit: Int, signal: Int)] {
    let plan: [(Int, Int, Int)] =
      self == .full
      ? [
        (1, 4, -63), (2, 3, -59), (3, 7, -69), (4, 2, -56), (5, 5, -51), (6, 1, -72), (7, 2, -63),
        (8, 3, -68),
      ]
      : [(8, 3, -58), (9, 6, -49)]
    return plan.flatMap { unit, count, peak in
      (0..<count).map { (unit, peak - abs($0 - count / 2)) }
    }
  }
}

public struct Tag: Identifiable, Equatable, Sendable {
  public let id: Int
  public var hits: Int
  public var peak: Int
  public var epc: String { "DEMO-1-CHR-100-\(id)" }
}

public struct Session: Codable, Equatable, Sendable {
  public let round: Round
  public private(set) var reads = 0
  public private(set) var accepted = false
  public var complete: Bool { reads == round.pulses.count }
  public var tags: [Tag] {
    var grouped = [Int: Tag]()
    for pulse in round.pulses.prefix(reads) {
      var tag = grouped[pulse.unit] ?? Tag(id: pulse.unit, hits: 0, peak: pulse.signal)
      tag.hits += 1
      tag.peak = max(tag.peak, pulse.signal)
      grouped[pulse.unit] = tag
    }
    return grouped.values.sorted { $0.id < $1.id }
  }

  mutating func tick() {
    if !complete { reads += 1 }
  }

  mutating func confirm() { accepted = true }

  func csv() throws -> Data {
    guard complete else { throw SyncError.incomplete }
    let prefix = "\(round.id),1,2026-01-19,\(round.rawValue),"
    var lines = ["session_id,store_id,week_of,kind,sku,epc,read_count,peak_rssi"]
    for tag in tags {
      lines.append(prefix + "CHR-100,\(tag.epc),\(tag.hits),\(tag.peak)")
    }
    if round == .full {
      lines += ["TBL-200", "UMB-300", "LAN-400", "CUS-500", "PLN-600"].map { prefix + $0 + ",,0," }
    }
    return Data((lines.joined(separator: "\n") + "\n").utf8)
  }
}

public struct Count: Codable, Equatable, Sendable {
  public private(set) var full = Session(round: .full)
  public private(set) var search = Session(round: .search)
  public init() {}
  public var current: Session { full.complete ? search : full }
  public var verified: Int { Set((full.tags + search.tags).map(\.id)).count }
  public var next: Session? { [full, search].first { $0.complete && !$0.accepted } }

  public mutating func tick() {
    if full.complete { search.tick() } else { full.tick() }
  }

  public mutating func confirm(_ receipt: Receipt) throws {
    guard let session = next, receipt.matches(session) else { throw SyncError.invalid }
    if session.round == .full { full.confirm() } else { search.confirm() }
  }

  public func save(to url: URL) throws {
    try FileManager.default.createDirectory(
      at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
    try JSONEncoder().encode(self).write(to: url, options: .atomic)
  }

  public static func load(from url: URL) throws -> Self {
    guard FileManager.default.fileExists(atPath: url.path) else { return Self() }
    let value = try JSONDecoder().decode(Self.self, from: Data(contentsOf: url))
    guard value.full.round == .full, value.search.round == .search,
      [value.full, value.search].allSatisfy({
        (0...$0.round.pulses.count).contains($0.reads) && (!$0.accepted || $0.complete)
      }), value.full.complete || value.search.reads == 0,
      !value.search.accepted || value.full.accepted
    else { throw SyncError.invalid }
    return value
  }
}

public enum SyncError: LocalizedError {
  case incomplete, invalid
  case rejected(Int)
  public var errorDescription: String? {
    switch self {
    case .incomplete: "Finish scanning before sending."
    case .invalid: "Unexpected session data. Check the local demo."
    case .rejected(let code):
      "Server returned \(code). Check the token and session. Your counts are saved."
    }
  }
}

public struct Receipt: Decodable, Sendable {
  public let status: String
  let session_id, week_of, kind: String
  let store_id, unique_tags, total_reads: Int
  func matches(_ s: Session) -> Bool {
    ["imported", "unchanged"].contains(status) && session_id == s.round.id && store_id == 1
      && week_of == "2026-01-19" && kind == s.round.rawValue && unique_tags == s.tags.count
      && total_reads == s.reads
  }
}

private final class LocalOnly: NSObject, URLSessionTaskDelegate {
  func urlSession(
    _ session: URLSession, task: URLSessionTask,
    willPerformHTTPRedirection response: HTTPURLResponse,
    newRequest request: URLRequest,
    completionHandler: @escaping @Sendable (URLRequest?) -> Void
  ) {
    completionHandler(nil)
  }
}

public func upload(_ session: Session, token: String, port: UInt16 = 8128) async throws -> Receipt {
  let url = URL(string: "http://127.0.0.1:\(port)/stores/1/imports")!
  var request = URLRequest(url: url, timeoutInterval: 15)
  request.httpMethod = "POST"
  request.setValue("text/csv", forHTTPHeaderField: "Content-Type")
  request.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
  request.httpBody = try session.csv()
  let client = URLSession(configuration: .ephemeral)
  defer { client.finishTasksAndInvalidate() }
  let (data, response) = try await client.data(for: request, delegate: LocalOnly())
  guard let http = response as? HTTPURLResponse else { throw SyncError.invalid }
  guard http.statusCode == 200 else { throw SyncError.rejected(http.statusCode) }
  let receipt = try JSONDecoder().decode(Receipt.self, from: data)
  guard receipt.matches(session) else { throw SyncError.invalid }
  return receipt
}
