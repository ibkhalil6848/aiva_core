import 'package:flutter/material.dart';

void main() => runApp(SimpleImageViewerApp());

class SimpleImageViewerApp extends StatelessWidget {
  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Simple Image Viewer',
      home: Scaffold(
        appBar: AppBar(title: Text('Simple Image Viewer')),
        body: Center(
          child: Image.network(
            'https://via.placeholder.com/600x400.png',
            loadingBuilder: (context, child, loadingProgress) {
              if (loadingProgress == null) return child;
              return CircularProgressIndicator();
            },
            errorBuilder: (context, error, stackTrace) => Icon(Icons.error),
          ),
        ),
      ),
    );
  }
}
