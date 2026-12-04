import 'package:dio/dio.dart';
import '../secure_storage.dart';
import '../models/edge_node.dart';
import '../models/alert_model.dart';
import '../models/stream_model.dart';

class ApiClient {
  // Configurable Central Django backend IP / Host
  static String baseUrl = 'http://10.0.2.2:8000'; // Default for Android Emulator; use LAN IP for real devices

  final Dio _dio = Dio(
    BaseOptions(
      connectTimeout: const Duration(seconds: 5),
      receiveTimeout: const Duration(seconds: 5),
      headers: {'Accept': 'application/json'},
    ),
  );
  final SecureTokenStorage _storage = SecureTokenStorage();
  final Map<String, String> _feedUrls = {};

  ApiClient({String? customBaseUrl}) {
    if (customBaseUrl != null) {
      baseUrl = customBaseUrl;
    }
    _dio.interceptors.add(InterceptorsWrapper(onRequest: (options, handler) async {
      final token = await _storage.getAccessToken();
      if (token != null && token.isNotEmpty) {
        options.headers['Authorization'] = 'Bearer $token';
      }
      handler.next(options);
    }));
  }

  // Fetch full system stats
  Future<Map<String, dynamic>> getStats() async {
    final response = await _dio.get('$baseUrl/api/v1/stats/');
    return response.data;
  }

  // Fetch all alerts
  Future<List<AlertModel>> getAlerts() async {
    final response = await _dio.get('$baseUrl/api/v1/alerts/live/');
    final List rawList = response.data['alerts'] ?? [];
    return rawList.map((e) => AlertModel.fromJson(e)).toList();
  }

  // Fetch all nodes
  Future<List<EdgeNode>> getNodes() async {
    final response = await _dio.get('$baseUrl/api/v1/nodes/');
    final List rawList = response.data['nodes'] ?? [];
    return rawList.map((e) => EdgeNode.fromJson(e)).toList();
  }

  // Add stream
  Future<void> addStream(String url) async {
    await _dio.post('$baseUrl/api/v1/streams/add/', data: {'url': url});
  }

  // Assign stream
  Future<void> assignStream(String url, String nodeId) async {
    await _dio.post(
      '$baseUrl/api/v1/streams/assign/',
      data: {'url': url, 'node_id': nodeId},
    );
  }

  // Clear alerts
  Future<void> clearAlerts() async {
    await _dio.post('$baseUrl/api/v1/alerts/clear/');
  }

  // Helper for MJPEG stream URL
  static String getMjpegUrl(String nodeId, int streamId) {
    return '$baseUrl/api/v1/streams/$nodeId/$streamId/mjpeg/';
  }

  Future<String> getMjpegFeedUrl(String nodeId, int streamId) async {
    final key = '$nodeId:$streamId';
    if (_feedUrls.containsKey(key)) return _feedUrls[key]!;
    final response = await _dio.post('$baseUrl/api/v1/streams/$nodeId/$streamId/feed-token/');
    final token = response.data['token'] as String;
    final url = '${getMjpegUrl(nodeId, streamId)}?token=${Uri.encodeQueryComponent(token)}';
    _feedUrls[key] = url;
    return url;
  }
}
