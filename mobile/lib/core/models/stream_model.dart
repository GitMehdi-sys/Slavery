class StreamStatsModel {
  final double fps;
  final double modelMs;
  final double e2eMs;
  final String nodeId;
  final int streamId;
  final String streamName;

  StreamStatsModel({
    required this.fps,
    required this.modelMs,
    required this.e2eMs,
    required this.nodeId,
    required this.streamId,
    required this.streamName,
  });

  factory StreamStatsModel.fromJson(Map<String, dynamic> json) {
    return StreamStatsModel(
      fps: (json['fps'] ?? 0.0).toDouble(),
      modelMs: (json['model_ms'] ?? 0.0).toDouble(),
      e2eMs: (json['e2e_ms'] ?? 0.0).toDouble(),
      nodeId: json['node_id'] ?? '',
      streamId: json['stream_id'] ?? 0,
      streamName: json['stream_name'] ?? 'Stream',
    );
  }
}
