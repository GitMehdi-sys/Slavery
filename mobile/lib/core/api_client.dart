import 'package:dio/dio.dart';
import 'secure_storage.dart';

class KarmaApiClient {
  static String baseUrl = 'http://10.0.2.2:8000';
  final SecureTokenStorage _storage = SecureTokenStorage();
  late final Dio _dio;

  KarmaApiClient({String? customBaseUrl}) {
    if (customBaseUrl != null) {
      baseUrl = customBaseUrl;
    }
    _dio = Dio(
      BaseOptions(
        baseUrl: baseUrl,
        connectTimeout: const Duration(seconds: 8),
        receiveTimeout: const Duration(seconds: 8),
        headers: {'Accept': 'application/json', 'Content-Type': 'application/json'},
      ),
    );

    _dio.interceptors.add(
      InterceptorsWrapper(
        onRequest: (options, handler) async {
          final skipAuth = options.extra['skipAuth'] == true;
          if (!skipAuth) {
            final token = await _storage.getAccessToken();
            if (token != null && token.isNotEmpty) {
              options.headers['Authorization'] = 'Bearer $token';
            }
          }
          handler.next(options);
        },
        onError: (err, handler) async {
          if (err.response?.statusCode == 401 && err.requestOptions.extra['retried'] != true) {
            final refresh = await _storage.getRefreshToken();
            if (refresh != null && refresh.isNotEmpty) {
              try {
                final refreshRes = await Dio(BaseOptions(baseUrl: baseUrl)).post(
                  '/api/v1/auth/token/refresh/',
                  data: {'refresh': refresh},
                );
                final newAccess = refreshRes.data['access'] as String?;
                if (newAccess != null) {
                  await _storage.saveTokens(
                    access: newAccess,
                    refresh: (refreshRes.data['refresh'] as String?) ?? refresh,
                  );
                  final opts = err.requestOptions;
                  opts.extra['retried'] = true;
                  opts.headers['Authorization'] = 'Bearer $newAccess';
                  final retryRes = await _dio.fetch(opts);
                  return handler.resolve(retryRes);
                }
              } catch (_) {
                await _storage.clear();
              }
            }
          }
          handler.next(err);
        },
      ),
    );
  }

  Dio get dio => _dio;

  Future<Response> get(String path, {Map<String, dynamic>? params, bool skipAuth = false}) {
    return _dio.get(
      path,
      queryParameters: params,
      options: Options(extra: {'skipAuth': skipAuth}),
    );
  }

  Future<Response> post(String path, {dynamic data, bool skipAuth = false}) {
    return _dio.post(
      path,
      data: data,
      options: Options(extra: {'skipAuth': skipAuth}),
    );
  }

  Future<Response> patch(String path, {dynamic data}) {
    return _dio.patch(path, data: data);
  }
}
