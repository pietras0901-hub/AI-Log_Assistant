import 'package:flutter/material.dart';

import '../services/api_service.dart';
import 'log_list_screen.dart';

/// Ekran logowania — pierwszy ekran aplikacji.
///
/// Po poprawnym zalogowaniu zastępuje się ekranem listy zdarzeń.
class LogowanieScreen extends StatefulWidget {
  final ApiService apiService;

  /// Komunikat wyświetlany po wejściu na ekran (np. o wygaśnięciu sesji).
  final String? komunikat;

  const LogowanieScreen({super.key, required this.apiService, this.komunikat});

  @override
  State<LogowanieScreen> createState() => _LogowanieScreenState();
}

class _LogowanieScreenState extends State<LogowanieScreen> {
  final _formKey = GlobalKey<FormState>();
  final _uzytkownikController = TextEditingController();
  final _hasloController = TextEditingController();

  bool _ladowanie = false;
  bool _ukryjHaslo = true;
  String? _blad;
  late String? _informacja = widget.komunikat;

  @override
  void dispose() {
    _uzytkownikController.dispose();
    _hasloController.dispose();
    super.dispose();
  }

  Future<void> _zaloguj() async {
    if (_ladowanie || !_formKey.currentState!.validate()) return;
    FocusScope.of(context).unfocus();

    setState(() {
      _ladowanie = true;
      _blad = null;
      _informacja = null;
    });

    try {
      await widget.apiService.zaloguj(
        _uzytkownikController.text.trim(),
        _hasloController.text,
      );
      if (!mounted) return;
      Navigator.of(context).pushReplacement(
        MaterialPageRoute(
          builder: (_) => LogListScreen(apiService: widget.apiService),
        ),
      );
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() {
        _ladowanie = false;
        _blad = e.message;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: SingleChildScrollView(
            padding: const EdgeInsets.all(24),
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 400),
              child: Form(
                key: _formKey,
                child: AutofillGroup(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Icon(Icons.manage_search,
                          size: 72, color: theme.colorScheme.primary),
                      const SizedBox(height: 12),
                      Text(
                        'AI Log Assistant',
                        style: theme.textTheme.headlineSmall,
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 4),
                      Text(
                        'Zaloguj się, aby przeglądać zdarzenia',
                        style: theme.textTheme.bodyMedium?.copyWith(
                          color: theme.colorScheme.onSurfaceVariant,
                        ),
                        textAlign: TextAlign.center,
                      ),
                      const SizedBox(height: 32),
                      if (_informacja != null)
                        _Komunikat(
                          tekst: _informacja!,
                          ikona: Icons.info_outline,
                          kolor: theme.colorScheme.tertiary,
                        ),
                      if (_blad != null)
                        _Komunikat(
                          tekst: _blad!,
                          ikona: Icons.error_outline,
                          kolor: theme.colorScheme.error,
                        ),
                      TextFormField(
                        controller: _uzytkownikController,
                        enabled: !_ladowanie,
                        autocorrect: false,
                        textInputAction: TextInputAction.next,
                        autofillHints: const [AutofillHints.username],
                        decoration: const InputDecoration(
                          labelText: 'Nazwa użytkownika',
                          prefixIcon: Icon(Icons.person_outline),
                          border: OutlineInputBorder(),
                        ),
                        validator: (v) => (v == null || v.trim().isEmpty)
                            ? 'Podaj nazwę użytkownika'
                            : null,
                      ),
                      const SizedBox(height: 16),
                      TextFormField(
                        controller: _hasloController,
                        enabled: !_ladowanie,
                        obscureText: _ukryjHaslo,
                        autocorrect: false,
                        enableSuggestions: false,
                        textInputAction: TextInputAction.done,
                        autofillHints: const [AutofillHints.password],
                        onFieldSubmitted: (_) => _zaloguj(),
                        decoration: InputDecoration(
                          labelText: 'Hasło',
                          prefixIcon: const Icon(Icons.lock_outline),
                          border: const OutlineInputBorder(),
                          suffixIcon: IconButton(
                            tooltip:
                                _ukryjHaslo ? 'Pokaż hasło' : 'Ukryj hasło',
                            icon: Icon(_ukryjHaslo
                                ? Icons.visibility_outlined
                                : Icons.visibility_off_outlined),
                            onPressed: () =>
                                setState(() => _ukryjHaslo = !_ukryjHaslo),
                          ),
                        ),
                        validator: (v) =>
                            (v == null || v.isEmpty) ? 'Podaj hasło' : null,
                      ),
                      const SizedBox(height: 24),
                      FilledButton(
                        onPressed: _ladowanie ? null : _zaloguj,
                        style: FilledButton.styleFrom(
                          minimumSize: const Size.fromHeight(48),
                        ),
                        child: _ladowanie
                            ? const SizedBox(
                                width: 22,
                                height: 22,
                                child:
                                    CircularProgressIndicator(strokeWidth: 2.5),
                              )
                            : const Text('Zaloguj'),
                      ),
                    ],
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}

/// Ramka z komunikatem (informacja lub błąd) nad polami formularza.
class _Komunikat extends StatelessWidget {
  final String tekst;
  final IconData ikona;
  final Color kolor;

  const _Komunikat({
    required this.tekst,
    required this.ikona,
    required this.kolor,
  });

  @override
  Widget build(BuildContext context) {
    return Container(
      margin: const EdgeInsets.only(bottom: 16),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: kolor.withValues(alpha: 0.10),
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: kolor.withValues(alpha: 0.5)),
      ),
      child: Row(
        children: [
          Icon(ikona, color: kolor, size: 20),
          const SizedBox(width: 8),
          Expanded(child: Text(tekst)),
        ],
      ),
    );
  }
}
