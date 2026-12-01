import 'dart:convert';
import 'dart:io';

/// Lightweight persistent JWT token store (uses app temp/docs file fallback when
/// platform secure storage plugins are not linked).
class SecureTokenStorage {
  static String? _accessToken;
  static String? _refreshToken;

  static File _storageFile() {
    final dir = Directory.systemTemp;
    return File('${dir.path}/slavery_jwt_store.json');
  }

  Future<void> saveTokens({required String access, required String refresh}) async {
    _accessToken = access;
    _refreshToken = refresh;
    try {
      await _storageFile().writeAsString(jsonEncode({
        'access': access,
        'refresh': refresh,
      }));
    } catch (_) {}
  }

  Future<String?> getAccessToken() async {
    if (_accessToken != null) return _accessToken;
    await _loadFromDisk();
    return _accessToken;
  }

  Future<String?> getRefreshToken() async {
    if (_refreshToken != null) return _refreshToken;
    await _loadFromDisk();
    return _refreshToken;
  }

  Future<void> clear() async {
    _accessToken = null;
    _refreshToken = null;
    try {
      final f = _storageFile();
      if (await f.exists()) {
        await f.delete();
      }
    } catch (_) {}
  }

  Future<void> _loadFromDisk() async {
    try {
      final f = _storageFile();
      if (await f.exists()) {
        final data = jsonDecode(await f.readAsString()) as Map<String, dynamic>;
        _accessToken = data['access'] as String?;
        _refreshToken = data['refresh'] as String?;
      }
    } catch (_) {}
  }
}
