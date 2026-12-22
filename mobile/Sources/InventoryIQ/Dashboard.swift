import SwiftUI

#if SWIFT_PACKAGE
  import Counter
#endif

@main
struct InventoryApp: App {
  var body: some Scene {
    WindowGroup {
      Dashboard()
        #if os(macOS)
          .frame(minWidth: 405, idealWidth: 450, minHeight: 630, idealHeight: 790)
        #endif
    }
    #if os(macOS)
      .commands { CommandGroup(replacing: .newItem) {} }
    #endif
  }
}

struct Dashboard: View {
  @Environment(\.scenePhase) var phase
  @State private var count = Count()
  @State private var ready = false
  @State private var scanning = false
  @State private var sending = false
  @State private var reset = false
  @State private var message = ""
  @State private var token = ProcessInfo.processInfo.environment["IQ_DEMO_TOKEN"] ?? ""
  let file = URL.applicationSupportDirectory.appending(path: "InventoryIQ/demo-v1.json")

  func persist(_ value: Count) throws {
    try value.save(to: file)
    count = value
  }

  func sync() async {
    defer { sending = false }
    do {
      while let next = count.next {
        let receipt = try await upload(next, token: token)
        var saved = count
        try saved.confirm(receipt)
        try persist(saved)
        message = receipt.status == "unchanged" ? "Already on server · no changes" : "Sync complete"
      }
    } catch { message = error.localizedDescription }
  }

  var body: some View {
    NavigationStack {
      List {
        Section {
          VStack(alignment: .leading, spacing: 12) {
            Label("SIMULATED RFID   /   STORE 1", systemImage: "wave.3.right")
              .font(.caption.bold()).foregroundStyle(.indigo)
            Text("Cypress Patio Chair").font(.title2.bold())
            Text("CHR-100  ·  Jan 19, 2026").foregroundStyle(.secondary)
            HStack {
              metric("Expected", 10)
              Spacer()
              metric("Detected", count.verified)
              Spacer()
              metric(count.full.complete ? "Pending" : "To scan", 10 - count.verified)
            }
            ProgressView(value: Double(count.verified), total: 10).tint(.teal)
          }.padding(.vertical, 8)
          if !count.search.complete {
            Button {
              scanning.toggle()
              message = ""
            } label: {
              Label(
                scanning
                  ? "Pause reader"
                  : count.full.complete ? "Search for missing units" : "Scan full count",
                systemImage: scanning ? "pause.fill" : "sensor.tag.radiowaves.forward.fill"
              )
              .frame(maxWidth: .infinity)
            }.buttonStyle(.borderedProminent).controlSize(.large)
              .disabled(!ready || sending)
          } else {
            Label("1 recovered · 1 still missing", systemImage: "checkmark.circle.fill")
              .foregroundStyle(.teal)
          }
        }
        Section("Sessions") {
          session(count.full, "Full count")
          session(count.search, "Targeted search")
        }
        Section {
          if count.next != nil {
            if ProcessInfo.processInfo.environment["IQ_DEMO_TOKEN"] == nil {
              SecureField("Local import token", text: $token)
            }
            Button {
              sending = true
              Task { await sync() }
            } label: {
              Label("Sync saved sessions", systemImage: "arrow.triangle.2.circlepath").frame(
                maxWidth: .infinity)
            }.buttonStyle(.borderedProminent).controlSize(.large).disabled(
              scanning || sending || token.isEmpty)
          }
          if sending { ProgressView() }
          if !message.isEmpty { Text(message).foregroundStyle(.secondary) }
          Button("Restart local demo", role: .destructive) { reset = true }
            .disabled(scanning || sending || !ready)
        } footer: {
          Text("Saved on this device. Sync sends completed sessions to the local API on port 8128.")
        }
      }
      .navigationTitle("Inventory IQ")
      .confirmationDialog(
        "Clear local progress? Server records will remain.", isPresented: $reset,
        titleVisibility: .visible
      ) {
        Button("Restart", role: .destructive) {
          do {
            try persist(Count())
            message = ""
          } catch { message = error.localizedDescription }
        }
      }
    }
    .onAppear {
      do {
        count = try Count.load(from: file)
        ready = true
      } catch { message = error.localizedDescription }
    }
    #if os(iOS)
      .onChange(of: phase) { _, phase in if phase != .active { scanning = false } }
    #endif
    .task(id: scanning) {
      guard scanning else { return }
      let round = count.current.round
      do {
        while scanning && count.current.round == round && !count.search.complete {
          try await Task.sleep(for: .milliseconds(180))
          try Task.checkCancellation()
          var value = count
          value.tick()
          try persist(value)
        }
      } catch is CancellationError { return } catch { message = error.localizedDescription }
      scanning = false
    }
  }

  func metric(_ name: String, _ value: Int) -> some View {
    VStack(alignment: .leading) {
      Text(String(value)).font(.title.bold().monospacedDigit())
      Text(name).font(.caption).foregroundStyle(.secondary)
    }
  }

  func session(_ session: Session, _ title: String) -> some View {
    DisclosureGroup {
      ForEach(session.tags) { tag in
        VStack(alignment: .leading) {
          Text(tag.epc).font(.callout.monospaced())
          Text("\(tag.hits) reads · Peak \(tag.peak) dBm").font(.caption)
          if session.round == .search {
            Text(
              count.full.tags.contains(where: { $0.id == tag.id }) ? "Already counted" : "Recovered"
            )
            .foregroundStyle(.teal)
          }
        }
      }
    } label: {
      VStack(alignment: .leading, spacing: 4) {
        Text(title).bold()
        Text(
          "\(session.reads) reads · \(session.tags.count) tags · "
            + (session.accepted
              ? "Synced"
              : session.complete ? "Queued" : session.reads == 0 ? "Ready" : "In progress")
        )
        .font(.caption).foregroundStyle(.secondary)
      }
    }
  }
}
