---
title: Federated learning metrics notes (synthetic)
---
# Federated learning metrics notes (synthetic)

## Measurement glossary

An encrypted update size in federated learning measures encrypted bytes. In federated learning, a smaller encrypted update may help communication. Protocol notes discuss how to compare encrypted update size with other metrics in federated learning. Timing can cover compute and communication. This glossary reports no experimental results.

## Serialization

Serialization converts numerical arrays into protocol messages. Compression headers and transport framing can affect recorded message sizes.
