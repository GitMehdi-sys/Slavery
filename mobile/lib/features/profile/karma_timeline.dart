import 'package:flutter/material.dart';

class KarmaTimeline extends StatelessWidget {
  final List<Map<String, dynamic>> transactions;
  final String apiBaseUrl;

  const KarmaTimeline({
    super.key,
    required this.transactions,
    required this.apiBaseUrl,
  });

  @override
  Widget build(BuildContext context) {
    if (transactions.isEmpty) {
      return const Center(
        child: Text('No karma transactions yet.', style: TextStyle(color: Colors.grey)),
      );
    }

    return ListView.builder(
      padding: const EdgeInsets.all(12),
      itemCount: transactions.length,
      itemBuilder: (context, index) {
        final tx = transactions[index];
        final delta = (tx['delta'] ?? 0) as int;
        final isPos = delta >= 0;
        final color = isPos ? const Color(0xFF00FF88) : const Color(0xFFFF3355);
        final snapUrl = tx['snapshotSignedUrl'] as String?;

        return Card(
          margin: const EdgeInsets.only(bottom: 10),
          child: ListTile(
            leading: snapUrl != null
                ? GestureDetector(
                    onTap: () {
                      showDialog(
                        context: context,
                        builder: (_) => Dialog(
                          child: Image.network('$apiBaseUrl$snapUrl'),
                        ),
                      );
                    },
                    child: ClipRRect(
                      borderRadius: BorderRadius.circular(6),
                      child: Image.network(
                        '$apiBaseUrl$snapUrl',
                        width: 44,
                        height: 44,
                        fit: BoxFit.cover,
                        errorBuilder: (_, __, ___) => const Icon(Icons.image_not_supported),
                      ),
                    ),
                  )
                : Icon(isPos ? Icons.add_circle : Icons.remove_circle, color: color),
            title: Text((tx['actionTitle'] ?? tx['actionKey'] ?? '').toString()),
            subtitle: Text('${tx['description'] ?? ''}\n@${tx['nodeId'] ?? ''}'),
            isThreeLine: true,
            trailing: Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
              decoration: BoxDecoration(
                color: color.withOpacity(0.15),
                borderRadius: BorderRadius.circular(6),
              ),
              child: Text(
                isPos ? '+$delta' : '$delta',
                style: TextStyle(color: color, fontWeight: FontWeight.bold),
              ),
            ),
          ),
        );
      },
    );
  }
}
