import 'package:flutter/foundation.dart';
import '../../core/api_client.dart';
import '../../core/secure_storage.dart';
import '../../core/ws_client.dart';

class UserProfileModel {
  final int id;
  final String email;
  final String gamertag;
  final String level;
  final int totalKarma;
  final int? karmaRank;
  final int streakDays;
  final bool faceEnrolled;
  final int achievementCount;

  UserProfileModel({
    required this.id,
    required this.email,
    required this.gamertag,
    required this.level,
    required this.totalKarma,
    required this.karmaRank,
    required this.streakDays,
    required this.faceEnrolled,
    required this.achievementCount,
  });

  factory UserProfileModel.fromJson(Map<String, dynamic> json) {
    return UserProfileModel(
      id: (json['id'] ?? 0) as int,
      email: (json['email'] ?? '').toString(),
      gamertag: (json['gamertag'] ?? '').toString(),
      level: (json['level'] ?? 'citizen').toString(),
      totalKarma: (json['total_karma'] ?? 0) as int,
      karmaRank: json['karma_rank'] as int?,
      streakDays: (json['streak_days'] ?? 0) as int,
      faceEnrolled: (json['face_enrolled'] ?? false) as bool,
      achievementCount: (json['achievement_count'] ?? 0) as int,
    );
  }
}

class AuthProvider extends ChangeNotifier {
  final KarmaApiClient api = KarmaApiClient();
  final SecureTokenStorage storage = SecureTokenStorage();
  final WebSocketClient wsClient = WebSocketClient();

  UserProfileModel? currentUser;
  bool isLoading = false;
  String? errorMessage;

  Future<bool> login(String email, String password) async {
    isLoading = true;
    errorMessage = null;
    notifyListeners();
    try {
      final res = await api.post(
        '/api/v1/auth/login/',
        data: {'email': email, 'password': password},
        skipAuth: true,
      );
      await storage.saveTokens(
        access: res.data['access'].toString(),
        refresh: res.data['refresh'].toString(),
      );
      currentUser = UserProfileModel.fromJson(res.data['user'] as Map<String, dynamic>);
      wsClient.connect(res.data['access'].toString());
      isLoading = false;
      notifyListeners();
      return true;
    } catch (e) {
      errorMessage = 'Login failed: $e';
      isLoading = false;
      notifyListeners();
      return false;
    }
  }

  Future<bool> register(String email, String password, String gamertag) async {
    isLoading = true;
    errorMessage = null;
    notifyListeners();
    try {
      final res = await api.post(
        '/api/v1/auth/register/',
        data: {'email': email, 'password': password, 'gamertag': gamertag},
        skipAuth: true,
      );
      await storage.saveTokens(
        access: res.data['access'].toString(),
        refresh: res.data['refresh'].toString(),
      );
      currentUser = UserProfileModel.fromJson(res.data['user'] as Map<String, dynamic>);
      wsClient.connect(res.data['access'].toString());
      isLoading = false;
      notifyListeners();
      return true;
    } catch (e) {
      errorMessage = 'Registration failed: $e';
      isLoading = false;
      notifyListeners();
      return false;
    }
  }

  Future<void> refreshSession() async {
    final token = await storage.getAccessToken();
    if (token == null) return;
    try {
      final res = await api.get('/api/v1/auth/me/');
      currentUser = UserProfileModel.fromJson(res.data as Map<String, dynamic>);
      wsClient.connect(token);
      notifyListeners();
    } catch (_) {
      await logout();
    }
  }

  Future<void> logout() async {
    final refresh = await storage.getRefreshToken();
    if (refresh != null) {
      try {
        await api.post('/api/v1/auth/logout/', data: {'refresh': refresh});
      } catch (_) {}
    }
    wsClient.disconnect();
    await storage.clear();
    currentUser = null;
    notifyListeners();
  }
}
