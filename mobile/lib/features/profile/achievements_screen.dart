import 'package:flutter/material.dart';

class AchievementsScreen extends StatelessWidget {
  final List<Map<String, dynamic>> achievements;

  const AchievementsScreen({super.key, required this.achievements});

  @override
  Widget build(BuildContext context) {
    if (achievements.isEmpty) {
      return const Center(
        child: Text('No achievements available.', style: TextStyle(color: Colors.grey)),
      );
    }

    return GridView.builder(
      padding: const EdgeInsets.all(12),
      gridDelegate: const SliverGridDelegateWithFixedCrossAxisCount(
        crossAxisCount: 2,
        crossAxisSpacing: 12,
        mainAxisSpacing: 12,
        childAspectRatio: 0.95,
      ),
      itemCount: achievements.length,
      itemBuilder: (context, index) {
        final ach = achievements[index];
        final unlocked = ach['unlockedAt'] != null;
        return Card(
          color: unlocked ? const Color(0xFF111820) : const Color(0xFF0D1117),
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(
                  Icons.emoji_events,
                  size: 40,
                  color: unlocked ? const Color(0xFFFFAA00) : Colors.grey.shade700,
                ),
                const SizedBox(height: 10),
                Text(
                  (ach['title'] ?? '').toString(),
                  textAlign: TextAlign.center,
                  style: TextStyle(
                    fontWeight: FontWeight.bold,
                    color: unlocked ? Colors.white : Colors.grey,
                  ),
                ),
                const SizedBox(height: 6),
                Text(
                  (ach['description'] ?? '').toString(),
                  textAlign: TextAlign.center,
                  maxLines: 2,
                  overflow: TextOverflow.ellipsis,
                  style: const TextStyle(fontSize: 11, color: Colors.grey),
                ),
                const SizedBox(height: 8),
                Text(
                  unlocked ? 'UNLOCKED' : 'LOCKED',
                  style: TextStyle(
                    fontSize: 10,
                    fontWeight: FontWeight.bold,
                    color: unlocked ? const Color(0xFF00FF88) : Colors.grey,
                  ),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
