import 'dart:async';
import 'dart:convert';
import 'dart:math';
import 'package:web_socket_channel/web_socket_channel.dart';

class WSMessage {
  final String event;
  final dynamic data;

  WSMessage({required this.event, required this.data});

  factory WSMessage.fromJson(Map<String, dynamic> json) {
    return WSMessage(
      event: (json['event'] ?? json['type'] ?? '').toString(),
      data: json['data'],
    );
  }
}

class WebSocketClient {
  final String baseWsUrl;
  WebSocketChannel? _channel;
  StreamSubscription? _sub;
  final StreamController<WSMessage> _controller = StreamController<WSMessage>.broadcast();
  String? _token;
  int _attempt = 0;
  bool _manualDisconnect = false;
  Timer? _reconnectTimer;

  WebSocketClient({this.baseWsUrl = 'ws://10.0.2.2:8000'});

  Stream<WSMessage> get messages => _controller.stream;

  void connect(String token) {
    _token = token;
    _manualDisconnect = false;
    _attempt = 0;
    _open();
  }

  void _open() {
    if (_manualDisconnect || _token == null) return;
    _sub?.cancel();
    _channel?.sink.close();

    final uri = Uri.parse('$baseWsUrl/ws/user/?token=${Uri.encodeComponent(_token!)}');
    _channel = WebSocketChannel.connect(uri);
    _sub = _channel!.stream.listen(
      (raw) {
        _attempt = 0;
        try {
          final parsed = jsonDecode(raw.toString()) as Map<String, dynamic>;
          _controller.add(WSMessage.fromJson(parsed));
        } catch (_) {}
      },
      onError: (_) => _scheduleReconnect(),
      onDone: () => _scheduleReconnect(),
    );
  }

  void _scheduleReconnect() {
    if (_manualDisconnect) return;
    _reconnectTimer?.cancel();
    final delaySecs = min(30, pow(2, _attempt).toInt());
    _attempt++;
    _reconnectTimer = Timer(Duration(seconds: delaySecs), _open);
  }

  void disconnect() {
    _manualDisconnect = true;
    _reconnectTimer?.cancel();
    _sub?.cancel();
    _channel?.sink.close();
  }

  void dispose() {
    disconnect();
    _controller.close();
  }
}
