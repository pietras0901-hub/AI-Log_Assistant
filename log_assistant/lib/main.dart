import 'package:flutter/material.dart';

import 'screens/logowanie_screen.dart';
import 'services/api_service.dart';

void main() {
  runApp(const LogAssistantApp());
}

/// Punkt wejścia aplikacji AI Log Assistant (CyberTech Solutions).
class LogAssistantApp extends StatefulWidget {
  const LogAssistantApp({super.key});

  @override
  State<LogAssistantApp> createState() => _LogAssistantAppState();
}

class _LogAssistantAppState extends State<LogAssistantApp> {
  // Pojedyncza instancja serwisu współdzielona między ekranami.
  final ApiService _apiService = ApiService();

  final GlobalKey<NavigatorState> _navigatorKey = GlobalKey<NavigatorState>();

  @override
  void initState() {
    super.initState();
    // Wygasły token przy pobieraniu danych → powrót na ekran logowania.
    _apiService.onSesjaWygasla = () {
      _navigatorKey.currentState?.pushAndRemoveUntil(
        MaterialPageRoute(
          builder: (_) => LogowanieScreen(
            apiService: _apiService,
            komunikat: 'Sesja wygasła. Zaloguj się ponownie.',
          ),
        ),
        (_) => false,
      );
    };
  }

  @override
  void dispose() {
    _apiService.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      navigatorKey: _navigatorKey,
      title: 'AI Log Assistant',
      debugShowCheckedModeBanner: false,
      theme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF1565C0),
          brightness: Brightness.light,
        ),
      ),
      darkTheme: ThemeData(
        useMaterial3: true,
        colorScheme: ColorScheme.fromSeed(
          seedColor: const Color(0xFF1565C0),
          brightness: Brightness.dark,
        ),
      ),
      home: LogowanieScreen(apiService: _apiService),
    );
  }
}
