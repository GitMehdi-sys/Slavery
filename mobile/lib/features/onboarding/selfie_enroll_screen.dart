import 'package:flutter/material.dart';
import '../auth/auth_provider.dart';
import 'claim_history_screen.dart';

class SelfieEnrollScreen extends StatefulWidget {
  final AuthProvider authProvider;

  const SelfieEnrollScreen({super.key, required this.authProvider});

  @override
  State<SelfieEnrollScreen> createState() => _SelfieEnrollScreenState();
}

class _SelfieEnrollScreenState extends State<SelfieEnrollScreen> {
  final _base64Ctrl = TextEditingController();
  bool _submitting = false;
  String? _status;

  @override
  void dispose() {
    _base64Ctrl.dispose();
    super.dispose();
  }

  Future<void> _enroll() async {
    setState(() {
      _submitting = true;
      _status = null;
    });
    try {
      final raw = _base64Ctrl.text.trim();
      if (raw.isEmpty) {
        setState(() {
          _status = 'Provide a captured selfie base64 payload from camera_plus.';
          _submitting = false;
        });
        return;
      }
      await widget.authProvider.api.post(
        '/api/v1/identity/enroll-face/',
        data: {'selfie_base64': raw, 'liveness_challenge_passed': true},
      );
      await widget.authProvider.refreshSession();
      if (mounted) {
        Navigator.of(context).pushReplacement(
          MaterialPageRoute(
            builder: (_) => ClaimHistoryScreen(authProvider: widget.authProvider),
          ),
        );
      }
    } catch (e) {
      setState(() {
        _status = 'Enrollment failed: $e';
      });
    } finally {
      if (mounted) setState(() => _submitting = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Face Enrollment')),
      body: Padding(
        padding: const EdgeInsets.all(20),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            const Icon(Icons.face_retouching_natural, size: 64, color: Color(0xFF00D4FF)),
            const SizedBox(height: 12),
            const Text(
              'Biometric Face Enrollment',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 18, fontWeight: FontWeight.bold),
            ),
            const SizedBox(height: 8),
            const Text(
              'No raw face image is stored. The server computes a 512-d ArcFace embedding and discards the photo.',
              textAlign: TextAlign.center,
              style: TextStyle(fontSize: 12, color: Colors.grey),
            ),
            const SizedBox(height: 20),
            TextField(
              controller: _base64Ctrl,
              maxLines: 3,
              decoration: const InputDecoration(
                labelText: 'Selfie JPEG Base64 (from camera capture)',
                border: OutlineInputBorder(),
              ),
            ),
            if (_status != null) ...[
              const SizedBox(height: 12),
              Text(_status!, style: const TextStyle(color: Color(0xFFFF3355), fontSize: 12)),
            ],
            const SizedBox(height: 20),
            ElevatedButton.icon(
              onPressed: _submitting ? null : _enroll,
              icon: const Icon(Icons.camera_alt),
              label: Text(_submitting ? 'Enrolling...' : 'Enroll & Scan History'),
            ),
          ],
        ),
      ),
    );
  }
}
