import 'package:flutter/material.dart';
import '../auth/auth_provider.dart';

class ClaimHistoryScreen extends StatefulWidget {
  final AuthProvider authProvider;

  const ClaimHistoryScreen({super.key, required this.authProvider});

  @override
  State<ClaimHistoryScreen> createState() => _ClaimHistoryScreenState();
}

class _ClaimHistoryScreenState extends State<ClaimHistoryScreen> {
  bool _loading = true;
  bool _claiming = false;
  Map<String, dynamic>? _preview;
  String? _resultMsg;

  @override
  void initState() {
    super.initState();
    _loadPreview();
  }

  Future<void> _loadPreview() async {
    try {
      final res = await widget.authProvider.api.get('/api/v1/identity/claim/preview/');
      if (mounted) {
        setState(() {
          _preview = res.data as Map<String, dynamic>;
          _loading = false;
        });
      }
    } catch (e) {
      if (mounted) {
        setState(() {
          _resultMsg = 'Preview error: $e';
          _loading = false;
        });
      }
    }
  }

  Future<void> _confirmClaim() async {
    final anonId = _preview?['anonymous_identity_id'];
    if (anonId == null) return;
    setState(() => _claiming = true);
    try {
      final res = await widget.authProvider.api.post(
        '/api/v1/identity/claim/confirm/',
        data: {'anonymous_identity_id': anonId},
      );
      final data = res.data as Map<String, dynamic>;
      await widget.authProvider.refreshSession();
      if (mounted) {
        setState(() {
          _resultMsg = data['pending_review'] == true
              ? 'Pending Admin Review (borderline biometric confidence).'
              : 'History claimed! Transferred ${data['points_transferred'] ?? 0} karma points.';
        });
      }
    } catch (e) {
      if (mounted) setState(() => _resultMsg = 'Claim failed: $e');
    } finally {
      if (mounted) setState(() => _claiming = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final matchFound = _preview?['match_found'] == true;
    final stats = _preview?['unclaimed_stats'] as Map<String, dynamic>?;

    return Scaffold(
      appBar: AppBar(title: const Text('Claim Anonymous History')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : Padding(
              padding: const EdgeInsets.all(20),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  if (_resultMsg != null)
                    Container(
                      padding: const EdgeInsets.all(12),
                      margin: const EdgeInsets.only(bottom: 16),
                      decoration: BoxDecoration(
                        color: const Color(0xFF00D4FF).withOpacity(0.12),
                        borderRadius: BorderRadius.circular(8),
                      ),
                      child: Text(_resultMsg!, style: const TextStyle(color: Color(0xFF00D4FF))),
                    ),
                  if (!matchFound)
                    const Text(
                      'No unclaimed anonymous camera history matched your face embedding.',
                      style: TextStyle(color: Colors.grey),
                    )
                  else ...[
                    Card(
                      child: Padding(
                        padding: const EdgeInsets.all(16),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(
                              'Alias: ${_preview?['anonymous_alias']}',
                              style: const TextStyle(
                                fontSize: 18,
                                fontWeight: FontWeight.bold,
                                color: Color(0xFF00FF88),
                              ),
                            ),
                            const SizedBox(height: 8),
                            Text('Actions Detected: ${stats?['total_actions'] ?? 0}'),
                            Text('Accumulated Karma: ${stats?['accumulated_points'] ?? 0}'),
                            Text('First Spotted: ${stats?['first_seen'] ?? 'N/A'}'),
                          ],
                        ),
                      ),
                    ),
                    const SizedBox(height: 20),
                    ElevatedButton(
                      onPressed: _claiming ? null : _confirmClaim,
                      child: Text(_claiming ? 'Claiming...' : 'Claim My History'),
                    ),
                  ],
                ],
              ),
            ),
    );
  }
}
