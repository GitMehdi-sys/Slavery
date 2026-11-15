class AlertModel {
  final String category;
  final String level;
  final String title;
  final String message;
  final String? nodeId;
  final int? streamId;
  final String? suggestion;
  final String time;

  AlertModel({
    required this.category,
    required this.level,
    required this.title,
    required this.message,
    this.nodeId,
    this.streamId,
    this.suggestion,
    required this.time,
  });

  factory AlertModel.fromJson(Map<String, dynamic> json) {
    return AlertModel(
      category: json['category'] ?? 'general',
      level: json['level'] ?? 'info',
      title: json['title'] ?? '',
      message: json['message'] ?? '',
      nodeId: json['node_id'],
      streamId: json['stream_id'],
      suggestion: json['suggestion'],
      time: json['time'] ?? '',
    );
  }
}
