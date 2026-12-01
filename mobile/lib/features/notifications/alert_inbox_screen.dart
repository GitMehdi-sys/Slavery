import 'dart:async';
import 'package:flutter/material.dart';
import '../auth/auth_provider.dart';

class AlertInboxScreen extends StatefulWidget {
  final AuthProvider authProvider;

  const AlertInboxScreen({super.key, required this.authProvider});

  @override
  State<AlertInboxScreen> createState() => _AlertInboxScreenState();
}

class _AlertInboxScreenState extends State<AlertInboxScreen> {
  List<Map<String, dynamic>> _alerts = [];
  StreamSubscription? _wsSub;

  @override
  void initState() {
    super.initState();
    _load();
    _wsSub = widget.authProvider.wsClient.messages.listen((msg) {
      if (msg.event == 'ALERT_RECEIVED' && msg.data is Map<String, dynamic>) {
        if (mounted) {
          setState(() {
            _alerts.insert(0, msg.data as Map<String, dynamic>);
          });
        }
      }
    });
  }

  @override
  void dispose() {
    _wsSub?.cancel();
    super.dispose();
  }

  Future<void> _load() async {
    try {
      final res = await widget.authProvider.api.get('/api/v1/alerts/mine/');
      if (mounted) {
        setState(() {
          _alerts = ((res.data as List?) ?? []).cast<Map<String, dynamic>>();
        });
      }
    } catch (_) {}
  }

  Future<void> _markRead(dynamic id, int idx) async {
    try {
      await widget.authProvider.api.post('/api/v1/alerts/$id/read/');
      if (mounted) {
        setState(() {
          _alerts[idx]['isRead'] = true;
        });
      }
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final unread = _alerts.where((a) => a['isRead'] != true).toList();
    final read = _alerts.where((a) => a['isRead'] == true).toList();

    if (_alerts.isEmpty) {
      return const Center(
        child: Text('No personal or broadcast alerts.', style: TextStyle(color: Colors.grey)),
      );
    }

    return ListView(
      padding: const EdgeInsets.all(12),
      children: [
        if (unread.isNotEmpty) ...[
          const Text('UNREAD', style: TextStyle(fontSize: 11, fontWeight: FontWeight.bold, color: Color(0xFF00D4FF))),
          const SizedBox(height: 6),
          ...unread.map((a) {
            final idx = _alerts.indexOf(a);
            return Card(
              child: ListTile(
                title: Text((a['title'] ?? '').toString(), style: const TextStyle(fontWeight: FontWeight.bold)),
                subtitle: Text((a['message'] ?? '').toString()),
                trailing: IconButton(
                  icon: const Icon(Icons.done_all, color: Color(0xFF00FF88)),
                  onPressed: () => _markRead(a['id'], idx),
                ),
              ),
            );
          }),
          const SizedBox(height: 16),
        ],
        if (read.isNotEmpty) ...[
          const Text('READ', style: TextStyle(fontSize: 11, fontWeight: FontWeight.bold, color: Colors.grey)),
          const SizedBox(height: 6),
          ...read.map((a) => Card(
                color: const Color(0xFF0D1117),
                child: ListTile(
                  title: Text((a['title'] ?? '').toString(), style: const TextStyle(color: Colors.grey)),
                  subtitle: Text((a['message'] ?? '').toString(), style: const TextStyle(color: Colors.grey)),
                ),
              )),
        ],
      ],
    );
  }
}
