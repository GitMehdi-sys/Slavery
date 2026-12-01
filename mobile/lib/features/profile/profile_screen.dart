import 'dart:async';
import 'package:flutter/material.dart';
import '../../core/api_client.dart';
import '../auth/auth_provider.dart';
import '../onboarding/selfie_enroll_screen.dart';
import 'karma_timeline.dart';
import 'achievements_screen.dart';

class ProfileScreen extends StatefulWidget {
  final AuthProvider authProvider;

  const ProfileScreen({super.key, required this.authProvider});

  @override
  State<ProfileScreen> createState() => _ProfileScreenState();
}

class _ProfileScreenState extends State<ProfileScreen> {
  List<Map<String, dynamic>> _transactions = [];
  List<Map<String, dynamic>> _achievements = [];
  StreamSubscription? _wsSub;

  @override
  void initState() {
    super.initState();
    _load();
    _wsSub = widget.authProvider.wsClient.messages.listen((msg) {
      if (msg.event == 'KARMA_AWARDED' || msg.event == 'ACHIEVEMENT_UNLOCKED') {
        _load();
        widget.authProvider.refreshSession();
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
      final histRes = await widget.authProvider.api.get('/api/v1/karma/my-history/');
      final achRes = await widget.authProvider.api.get('/api/v1/achievements/');
      if (mounted) {
        setState(() {
          final results = (histRes.data['results'] as List?) ?? [];
          _transactions = results.cast<Map<String, dynamic>>();
          _achievements = ((achRes.data as List?) ?? []).cast<Map<String, dynamic>>();
        });
      }
    } catch (_) {}
  }

  @override
  Widget build(BuildContext context) {
    final user = widget.authProvider.currentUser;
    if (user == null) {
      return const Center(child: Text('Sign in to view your Citizen Profile'));
    }

    return DefaultTabController(
      length: 2,
      child: Column(
        children: [
          Container(
            padding: const EdgeInsets.all(16),
            color: const Color(0xFF0D1117),
            child: Row(
              children: [
                CircleAvatar(
                  radius: 26,
                  backgroundColor: const Color(0xFF00D4FF).withOpacity(0.2),
                  child: Text(
                    user.gamertag.isNotEmpty ? user.gamertag[0].toUpperCase() : '?',
                    style: const TextStyle(color: Color(0xFF00D4FF), fontWeight: FontWeight.bold),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(user.gamertag, style: const TextStyle(fontSize: 16, fontWeight: FontWeight.bold)),
                      Text(
                        '${user.level.toUpperCase()} · Rank #${user.karmaRank ?? '-'} · ${user.streakDays}d streak',
                        style: const TextStyle(fontSize: 11, color: Colors.grey),
                      ),
                    ],
                  ),
                ),
                Column(
                  crossAxisAlignment: CrossAxisAlignment.end,
                  children: [
                    Text(
                      '${user.totalKarma}',
                      style: TextStyle(
                        fontSize: 22,
                        fontWeight: FontWeight.bold,
                        color: user.totalKarma >= 0 ? const Color(0xFF00FF88) : const Color(0xFFFF3355),
                      ),
                    ),
                    TextButton(
                      onPressed: () {
                        Navigator.of(context).push(
                          MaterialPageRoute(
                            builder: (_) => SelfieEnrollScreen(authProvider: widget.authProvider),
                          ),
                        );
                      },
                      child: Text(user.faceEnrolled ? 'Re-Enroll Face' : 'Enroll Face'),
                    ),
                  ],
                ),
              ],
            ),
          ),
          const TabBar(
            tabs: [
              Tab(text: 'Timeline'),
              Tab(text: 'Achievements'),
            ],
          ),
          Expanded(
            child: TabBarView(
              children: [
                KarmaTimeline(
                  transactions: _transactions,
                  apiBaseUrl: KarmaApiClient.baseUrl,
                ),
                AchievementsScreen(achievements: _achievements),
              ],
            ),
          ),
        ],
      ),
    );
  }
}
