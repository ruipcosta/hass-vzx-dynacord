# Use Open Interface subscriptions, backed by a periodic full reread

Zone state comes from TCP subscriptions, so changes made in the Mixer's web interface appear immediately. We also read every value on connect, read a value back after setting it, and reread everything every 30 seconds.

The rereads look redundant but are not. On firmware 2.1.1893, subscribing does not send the current value, subscribing to the device name is rejected despite being documented, out-of-range levels are clamped without an error, and level changes made through the Open Interface were not pushed to any subscriber, including other connections. All our test connections shared one IP address, so changes from other Open Interface controllers may or may not be pushed.
