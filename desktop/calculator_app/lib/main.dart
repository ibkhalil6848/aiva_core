import 'package:flutter/material.dart';

void main() => runApp(CalculatorApp());

class CalculatorApp extends StatelessWidget {
  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Simple Calculator',
      home: CalculatorScreen(),
    );
  }
}

class CalculatorScreen extends StatefulWidget {
  @override
  _CalculatorScreenState createState() => _CalculatorScreenState();
}

class _CalculatorScreenState extends State<CalculatorScreen> {
  String _output = '0';
  String _operation = '';
  double _firstOperand = 0;
  bool _shouldResetScreen = false;

  void _numClick(String text) {
    setState(() {
      if (_shouldResetScreen || _output == '0') {
        _output = text;
        _shouldResetScreen = false;
      } else {
        _output += text;
      }
    });
  }

  void _operationClick(String op) {
    setState(() {
      _firstOperand = double.tryParse(_output) ?? 0;
      _operation = op;
      _shouldResetScreen = true;
    });
  }

  void _calculate() {
    double secondOperand = double.tryParse(_output) ?? 0;
    double result = 0;
    switch (_operation) {
      case '+':
        result = _firstOperand + secondOperand;
        break;
      case '-':
        result = _firstOperand - secondOperand;
        break;
      case '×':
        result = _firstOperand * secondOperand;
        break;
      case '÷':
        result = secondOperand != 0 ? _firstOperand / secondOperand : 0;
        break;
    }
    setState(() {
      _output = result.toString();
      _operation = '';
      _shouldResetScreen = true;
    });
  }

  void _clear() {
    setState(() {
      _output = '0';
      _firstOperand = 0;
      _operation = '';
      _shouldResetScreen = false;
    });
  }

  Widget _buildButton(String text, {Color? color, Function()? onPressed}) {
    return Expanded(
      child: Padding(
        padding: const EdgeInsets.all(4.0),
        child: ElevatedButton(
          style: ElevatedButton.styleFrom(
            primary: color ?? Colors.grey[800],
            padding: EdgeInsets.symmetric(vertical: 20),
          ),
          onPressed: onPressed,
          child: Text(
            text,
            style: TextStyle(fontSize: 24, color: Colors.white),
          ),
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      backgroundColor: Colors.black,
      appBar: AppBar(title: Text('Calculator'), backgroundColor: Colors.black),
      body: Column(
        children: [
          Expanded(
            child: Container(
              alignment: Alignment.bottomRight,
              padding: EdgeInsets.symmetric(horizontal: 12, vertical: 24),
              child: Text(
                _output,
                style: TextStyle(color: Colors.white, fontSize: 48),
                maxLines: 1,
                overflow: TextOverflow.ellipsis,
              ),
            ),
          ),
          Row(
            children: [
              _buildButton('7', onPressed: () => _numClick('7')),
              _buildButton('8', onPressed: () => _numClick('8')),
              _buildButton('9', onPressed: () => _numClick('9')),
              _buildButton('÷', color: Colors.orange, onPressed: () => _operationClick('÷')),
            ],
          ),
          Row(
            children: [
              _buildButton('4', onPressed: () => _numClick('4')),
              _buildButton('5', onPressed: () => _numClick('5')),
              _buildButton('6', onPressed: () => _numClick('6')),
              _buildButton('×', color: Colors.orange, onPressed: () => _operationClick('×')),
            ],
          ),
          Row(
            children: [
              _buildButton('1', onPressed: () => _numClick('1')),
              _buildButton('2', onPressed: () => _numClick('2')),
              _buildButton('3', onPressed: () => _numClick('3')),
              _buildButton('-', color: Colors.orange, onPressed: () => _operationClick('-')),
            ],
          ),
          Row(
            children: [
              _buildButton('C', color: Colors.red, onPressed: _clear),
              _buildButton('0', onPressed: () => _numClick('0')),
              _buildButton('=', color: Colors.green, onPressed: _calculate),
              _buildButton('+', color: Colors.orange, onPressed: () => _operationClick('+')),
            ],
          ),
        ],
      ),
    );
  }
}
