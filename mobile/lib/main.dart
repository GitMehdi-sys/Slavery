import 'dart:async';
import 'package:flutter/material.dart';
import 'core/api/api_client.dart';
import 'core/models/edge_node.dart';
import 'core/models/alert_model.dart';
import 'features/auth/auth_provider.dart';
import 'features/auth/login_screen.dart';
import 'features/profile/profile_screen.dart';
import 'features/notifications/alert_inbox_screen.dart';

void main() {
  runApp(const CctvCommandApp());
}

class CctvCommandApp extends StatelessWidget {
  const CctvCommandApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'CCTV HAR Command',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        brightness: Brightness.dark,
        scaffoldBackgroundColor: const Color(0xFF080C10),
        primaryColor: const Color(0xFF00D4FF),
        colorScheme: const ColorScheme.dark(
          primary: Color(0xFF00D4FF),
          secondary: Color(0xFF00FF88),
          surface: Color(0xFF0D1117),
        ),
        cardColor: const Color(0xFF111820),
        dividerColor: const Color(0xFF1E2D3D),
      ),
      home: const MainCommandScreen(),
    );
  }
}

class MainCommandScreen extends StatefulWidget {
  const MainCommandScreen({super.key});

  @override
  State<MainCommandScreen> createState() => _MainCommandScreenState();
}

class _MainCommandScreenState extends State<MainCommandScreen> {
  int _currentIndex = 0;
  final ApiClient _api = ApiClient();
  final AuthProvider _authProvider = AuthProvider();
  Timer? _timer;

  List<EdgeNode> _nodes = [];
  List<AlertModel> _alerts = [];
  Map<String, dynamic> _streamStats = {};
  int _activeStreamsCount = 0;
  bool _isLoading = true;

  @override
  void initState() {
    super.initState();
    _authProvider.refreshSession();
    _fetchData();
    _timer = Timer.periodic(const Duration(seconds: 2), (_) => _fetchData());
  }

  @override
  void dispose() {
    _timer?.cancel();
    _authProvider.wsClient.dispose();
    super.dispose();
  }

  Future<void> _fetchData() async {
    try {
      final stats = await _api.getStats();
      final alerts = await _api.getAlerts();

      if (mounted) {
        setState(() {
          final rawNodes = (stats['nodes'] as List? ?? []);
          _nodes = rawNodes.map((e) => EdgeNode.fromJson(e)).toList();
          _alerts = alerts;
          _streamStats = stats['stream_stats'] as Map<String, dynamic>? ?? {};
          final pool = stats['stream_pool'] as Map<String, dynamic>? ?? {};
          _activeStreamsCount = pool.values.where((v) => v != null).length;
          _isLoading = false;
        });
      }
    } catch (e) {
      // Backend maybe restarting or unreachable
    }
  }

  @override
  Widget build(BuildContext context) {
    final screens = [
      _buildOverviewTab(),
      _buildStreamsTab(),
      _buildNodesTab(),
      _buildAlertsTab(),
      AnimatedBuilder(
        animation: _authProvider,
        builder: (_, __) => _authProvider.currentUser == null
            ? Center(
                child: ElevatedButton.icon(
                  icon: const Icon(Icons.login),
                  label: const Text('Sign In / Register Citizen'),
                  onPressed: () {
                    Navigator.of(context).push(
                      MaterialPageRoute(
                        builder: (_) => LoginScreen(
                          authProvider: _authProvider,
                          onAuthenticated: () => Navigator.of(context).pop(),
                        ),
                      ),
                    );
                  },
                ),
              )
            : ProfileScreen(authProvider: _authProvider),
      ),
      AnimatedBuilder(
        animation: _authProvider,
        builder: (_, __) => _authProvider.currentUser == null
            ? const Center(child: Text('Sign in to view your Karma Inbox'))
            : AlertInboxScreen(authProvider: _authProvider),
      ),
    ];

    return Scaffold(
      appBar: AppBar(
        backgroundColor: const Color(0xFF0D1117),
        elevation: 0,
        title: Row(
          children: [
            Container(
              padding: const EdgeInsets.all(6),
              decoration: BoxDecoration(
                border: Border.all(color: const Color(0xFF00D4FF)),
                borderRadius: BorderRadius.circular(6),
              ),
              child: const Text('📡', style: TextStyle(fontSize: 16)),
            ),
            const SizedBox(width: 10),
            const Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  'CCTV COMMAND',
                  style: TextStyle(
                    fontSize: 14,
                    fontWeight: FontWeight.bold,
                    letterSpacing: 2,
                    color: Color(0xFF00D4FF),
                  ),
                ),
                Text(
                  'Flutter Distributed Mobile',
                  style: TextStyle(fontSize: 9, color: Colors.grey),
                ),
              ],
            ),
          ],
        ),
        actions: [
          IconButton(
            icon: const Icon(Icons.refresh, color: Color(0xFF00D4FF)),
            onPressed: _fetchData,
          ),
        ],
      ),
      body: _isLoading
          ? const Center(child: CircularProgressIndicator(color: Color(0xFF00D4FF)))
          : screens[_currentIndex],
      bottomNavigationBar: BottomNavigationBar(
        currentIndex: _currentIndex,
        onTap: (index) => setState(() => _currentIndex = index),
        backgroundColor: const Color(0xFF0D1117),
        selectedItemColor: const Color(0xFF00D4FF),
        unselectedItemColor: Colors.grey,
        type: BottomNavigationBarType.fixed,
        items: [
          const BottomNavigationBarItem(icon: Icon(Icons.dashboard), label: 'Overview'),
          const BottomNavigationBarItem(icon: Icon(Icons.videocam), label: 'Live Feeds'),
          const BottomNavigationBarItem(icon: Icon(Icons.memory), label: 'Nodes'),
          BottomNavigationBarItem(
            icon: Badge(
              label: Text('${_alerts.length}'),
              isLabelVisible: _alerts.isNotEmpty,
              child: const Icon(Icons.notifications),
            ),
            label: 'Alerts',
          ),
          const BottomNavigationBarItem(icon: Icon(Icons.person), label: 'Karma'),
          const BottomNavigationBarItem(icon: Icon(Icons.inbox), label: 'Inbox'),
        ],
      ),
    );
  }

  Widget _buildOverviewTab() {
    final onlineNodes = _nodes.where((n) => n.status == 'online').length;

    return SingleChildScrollView(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          // Stat Cards Grid
          GridView.count(
            crossAxisCount: 2,
            crossAxisSpacing: 12,
            mainAxisSpacing: 12,
            shrinkWrap: true,
            physics: const NeverScrollableScrollPhysics(),
            children: [
              _buildStatCard('ONLINE NODES', '$onlineNodes', const Color(0xFF00FF88)),
              _buildStatCard('ACTIVE STREAMS', '$_activeStreamsCount', const Color(0xFF00D4FF)),
              _buildStatCard('TOTAL ALERTS', '${_alerts.length}', const Color(0xFFFFAA00)),
              _buildStatCard('ACTIVE PIPELINES', '${_streamStats.length}', const Color(0xFF7B9CFF)),
            ],
          ),
          const SizedBox(height: 24),

          // Active Nodes Summary
          const Text(
            'ACTIVE EDGE NODES',
            style: TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.bold,
              letterSpacing: 1.5,
              color: Color(0xFF00D4FF),
            ),
          ),
          const SizedBox(height: 8),
          if (_nodes.isEmpty)
            const Text('No edge nodes connected.', style: TextStyle(color: Colors.grey, fontSize: 12))
          else
            ..._nodes.map((node) => Card(
                  margin: const EdgeInsets.only(bottom: 8),
                  child: ListTile(
                    leading: Icon(
                      Icons.circle,
                      size: 12,
                      color: node.status == 'online' ? const Color(0xFF00FF88) : const Color(0xFFFF3355),
                    ),
                    title: Text(node.nodeId, style: const TextStyle(fontWeight: FontWeight.bold)),
                    subtitle: Text('${node.hostname} · ${node.cpuCores} cores · ${node.ramGb}GB'),
                    trailing: Text(
                      '${node.avgFps.toStringAsFixed(1)} FPS',
                      style: const TextStyle(color: Color(0xFF00FF88), fontWeight: FontWeight.bold),
                    ),
                  ),
                )),
        ],
      ),
    );
  }

  Widget _buildStreamsTab() {
    if (_streamStats.isEmpty) {
      return const Center(
        child: Text(
          'No active video streams.\nAssign streams to start processing.',
          textAlign: TextAlign.center,
          style: TextStyle(color: Colors.grey),
        ),
      );
    }

    return ListView(
      padding: const EdgeInsets.all(12),
      children: _streamStats.entries.map((entry) {
        final key = entry.key;
        final data = entry.value as Map<String, dynamic>;
        final parts = key.split(':');
        final nodeId = parts[0];
        final streamId = int.tryParse(parts.length > 1 ? parts[1] : '0') ?? 0;
        final streamName = data['stream_name'] ?? 'Stream $streamId';
        final fps = (data['fps'] ?? 0.0).toDouble();
        final modelMs = (data['model_ms'] ?? 0.0).toDouble();
        final e2eMs = (data['e2e_ms'] ?? 0.0).toDouble();

        return Card(
          margin: const EdgeInsets.only(bottom: 16),
          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Container(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                color: Colors.black26,
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(
                      streamName,
                      style: const TextStyle(
                        fontWeight: FontWeight.bold,
                        color: Color(0xFF00D4FF),
                      ),
                    ),
                    Text(
                      '${fps.toStringAsFixed(1)} FPS',
                      style: const TextStyle(
                        color: Color(0xFF00FF88),
                        fontWeight: FontWeight.bold,
                      ),
                    ),
                  ],
                ),
              ),
              // Stream Video Placeholder / Image View
              Container(
                height: 180,
                color: Colors.black,
                child: Center(
                  child: Image.network(
                    ApiClient.getMjpegUrl(nodeId, streamId),
                    fit: BoxFit.cover,
                    width: double.infinity,
                    errorBuilder: (_, __, ___) => const Column(
                      mainAxisAlignment: MainAxisAlignment.center,
                      children: [
                        Icon(Icons.videocam_off, color: Colors.grey, size: 36),
                        SizedBox(height: 6),
                        Text('Stream feed unavailable', style: TextStyle(color: Colors.grey, fontSize: 11)),
                      ],
                    ),
                  ),
                ),
              ),
              Padding(
                padding: const EdgeInsets.all(10),
                child: Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text('Model: ${modelMs.toStringAsFixed(1)}ms', style: const TextStyle(fontSize: 11, color: Colors.grey)),
                    Text('E2E: ${e2eMs.toStringAsFixed(1)}ms', style: const TextStyle(fontSize: 11, color: Colors.grey)),
                    Text(nodeId, style: const TextStyle(fontSize: 11, color: Color(0xFF00D4FF))),
                  ],
                ),
              ),
            ],
          ),
        );
      }).toList(),
    );
  }

  Widget _buildNodesTab() {
    return ListView.builder(
      padding: const EdgeInsets.all(12),
      itemCount: _nodes.length,
      itemBuilder: (context, index) {
        final node = _nodes[index];
        return Card(
          margin: const EdgeInsets.only(bottom: 12),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Row(
                  mainAxisAlignment: MainAxisAlignment.spaceBetween,
                  children: [
                    Text(node.nodeId, style: const TextStyle(fontSize: 14, fontWeight: FontWeight.bold)),
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 2),
                      decoration: BoxDecoration(
                        color: node.status == 'online'
                            ? const Color(0xFF00FF88).withOpacity(0.15)
                            : const Color(0xFFFF3355).withOpacity(0.15),
                        borderRadius: BorderRadius.circular(4),
                      ),
                      child: Text(
                        node.status.toUpperCase(),
                        style: TextStyle(
                          fontSize: 10,
                          fontWeight: FontWeight.bold,
                          color: node.status == 'online' ? const Color(0xFF00FF88) : const Color(0xFFFF3355),
                        ),
                      ),
                    ),
                  ],
                ),
                const SizedBox(height: 6),
                Text(
                  '${node.hostname} · ${node.platform} · Max ${node.maxStreams} streams',
                  style: const TextStyle(fontSize: 11, color: Colors.grey),
                ),
                const SizedBox(height: 12),
                Row(
                  children: [
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('CPU: ${node.cpuPct.toStringAsFixed(0)}%', style: const TextStyle(fontSize: 10, color: Colors.grey)),
                          const SizedBox(height: 4),
                          LinearProgressIndicator(
                            value: node.cpuPct / 100,
                            color: const Color(0xFF00D4FF),
                            backgroundColor: const Color(0xFF1E2D3D),
                          ),
                        ],
                      ),
                    ),
                    const SizedBox(width: 16),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text('RAM: ${node.ramPct.toStringAsFixed(0)}%', style: const TextStyle(fontSize: 10, color: Colors.grey)),
                          const SizedBox(height: 4),
                          LinearProgressIndicator(
                            value: node.ramPct / 100,
                            color: const Color(0xFF00FF88),
                            backgroundColor: const Color(0xFF1E2D3D),
                          ),
                        ],
                      ),
                    ),
                  ],
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  Widget _buildAlertsTab() {
    return Column(
      children: [
        Padding(
          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
          child: Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Text('ACTIVE ALERTS (${_alerts.length})', style: const TextStyle(fontWeight: FontWeight.bold, fontSize: 12)),
              TextButton(
                onPressed: () async {
                  await _api.clearAlerts();
                  _fetchData();
                },
                child: const Text('Clear All', style: TextStyle(color: Color(0xFFFF3355))),
              ),
            ],
          ),
        ),
        Expanded(
          child: _alerts.isEmpty
              ? const Center(child: Text('No active alerts', style: TextStyle(color: Colors.grey)))
              : ListView.builder(
                  padding: const EdgeInsets.all(12),
                  itemCount: _alerts.length,
                  itemBuilder: (context, index) {
                    final alert = _alerts[index];
                    final color = alert.level == 'critical'
                        ? const Color(0xFFFF3355)
                        : alert.level == 'warning'
                            ? const Color(0xFFFFAA00)
                            : const Color(0xFF00D4FF);

                    return Card(
                      margin: const EdgeInsets.only(bottom: 8),
                      child: Padding(
                        padding: const EdgeInsets.all(12),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              mainAxisAlignment: MainAxisAlignment.spaceBetween,
                              children: [
                                Text(alert.title, style: TextStyle(color: color, fontWeight: FontWeight.bold, fontSize: 13)),
                                Text(alert.time, style: const TextStyle(fontSize: 10, color: Colors.grey)),
                              ],
                            ),
                            const SizedBox(height: 4),
                            Text(alert.message, style: const TextStyle(fontSize: 11, color: Colors.white70)),
                            if (alert.suggestion != null) ...[
                              const SizedBox(height: 6),
                              Container(
                                padding: const EdgeInsets.all(6),
                                decoration: BoxDecoration(
                                  color: const Color(0xFF00D4FF).withOpacity(0.08),
                                  borderRadius: BorderRadius.circular(4),
                                ),
                                child: Text('💡 ${alert.suggestion}', style: const TextStyle(fontSize: 10, color: Color(0xFF00D4FF))),
                              ),
                            ],
                          ],
                        ),
                      ),
                    );
                  },
                ),
        ),
      ],
    );
  }

  Widget _buildStatCard(String label, String value, Color color) {
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(14),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisAlignment: MainAxisAlignment.spaceBetween,
          children: [
            Text(label, style: const TextStyle(fontSize: 10, color: Colors.grey, fontWeight: FontWeight.bold, letterSpacing: 1)),
            Text(value, style: TextStyle(fontSize: 26, fontWeight: FontWeight.bold, color: color)),
          ],
        ),
      ),
    );
  }
}
