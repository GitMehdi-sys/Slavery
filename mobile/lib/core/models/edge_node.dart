class EdgeNode {
  final String nodeId;
  final String hostname;
  final int cpuCores;
  final double ramGb;
  final int maxStreams;
  final String platform;
  final String status;
  final double cpuPct;
  final double ramPct;
  final int streamCount;
  final double avgFps;

  EdgeNode({
    required this.nodeId,
    required this.hostname,
    required this.cpuCores,
    required this.ramGb,
    required this.maxStreams,
    required this.platform,
    required this.status,
    required this.cpuPct,
    required this.ramPct,
    required this.streamCount,
    required this.avgFps,
  });

  factory EdgeNode.fromJson(Map<String, dynamic> json) {
    return EdgeNode(
      nodeId: json['node_id'] ?? '',
      hostname: json['hostname'] ?? 'unknown',
      cpuCores: json['cpu_cores'] ?? 0,
      ramGb: (json['ram_gb'] ?? 0.0).toDouble(),
      maxStreams: json['max_streams'] ?? 4,
      platform: json['platform'] ?? 'unknown',
      status: json['status'] ?? 'offline',
      cpuPct: (json['cpu_pct'] ?? 0.0).toDouble(),
      ramPct: (json['ram_pct'] ?? 0.0).toDouble(),
      streamCount: json['stream_count'] ?? 0,
      avgFps: (json['avg_fps'] ?? 0.0).toDouble(),
    );
  }
}
