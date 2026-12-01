import 'package:flutter/material.dart';
import 'auth_provider.dart';

class RegisterScreen extends StatefulWidget {
  final AuthProvider authProvider;
  final VoidCallback onAuthenticated;

  const RegisterScreen({
    super.key,
    required this.authProvider,
    required this.onAuthenticated,
  });

  @override
  State<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends State<RegisterScreen> {
  final _gamertagCtrl = TextEditingController();
  final _emailCtrl = TextEditingController();
  final _passCtrl = TextEditingController();

  @override
  void dispose() {
    _gamertagCtrl.dispose();
    _emailCtrl.dispose();
    _passCtrl.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final ok = await widget.authProvider.register(
      _emailCtrl.text.trim(),
      _passCtrl.text,
      _gamertagCtrl.text.trim(),
    );
    if (ok && mounted) {
      Navigator.of(context).pop();
      widget.onAuthenticated();
    }
  }

  @override
  Widget build(BuildContext context) {
    return AnimatedBuilder(
      animation: widget.authProvider,
      builder: (context, _) {
        final loading = widget.authProvider.isLoading;
        return Scaffold(
          appBar: AppBar(title: const Text('Citizen Registration')),
          body: Padding(
            padding: const EdgeInsets.all(20),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                TextField(
                  controller: _gamertagCtrl,
                  decoration: const InputDecoration(labelText: 'Gamertag'),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _emailCtrl,
                  decoration: const InputDecoration(labelText: 'Email'),
                ),
                const SizedBox(height: 12),
                TextField(
                  controller: _passCtrl,
                  obscureText: true,
                  decoration: const InputDecoration(labelText: 'Password'),
                ),
                const SizedBox(height: 20),
                ElevatedButton(
                  onPressed: loading ? null : _submit,
                  child: Text(loading ? 'Creating...' : 'Create Account'),
                ),
              ],
            ),
          ),
        );
      },
    );
  }
}
