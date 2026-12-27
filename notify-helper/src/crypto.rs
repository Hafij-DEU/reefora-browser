// SPDX-License-Identifier: GPL-3.0-only
//! Decrypts push messages (RFC 8188 and RFC 8291, "aes128gcm").

use base64::{engine::general_purpose::URL_SAFE_NO_PAD, Engine};
use p256::elliptic_curve::sec1::ToEncodedPoint;
use ring::rand::{SecureRandom, SystemRandom};
use ring::{aead, hkdf};

pub fn b64(data: &[u8]) -> String {
    URL_SAFE_NO_PAD.encode(data)
}

pub fn unb64(text: &str) -> Option<Vec<u8>> {
    URL_SAFE_NO_PAD.decode(text.trim_end_matches('=')).ok()
}

pub fn random<const N: usize>() -> [u8; N] {
    let mut out = [0; N];
    SystemRandom::new().fill(&mut out).expect("random numbers");
    out
}

pub struct Keys {
    secret: p256::SecretKey,
    pub auth: Vec<u8>,
}

impl Keys {
    pub fn new() -> Keys {
        loop {
            // Nearly every number is a valid key.
            if let Ok(secret) = p256::SecretKey::from_slice(&random::<32>()) {
                return Keys { secret, auth: random::<16>().to_vec() };
            }
        }
    }

    pub fn load(secret: &str, auth: &str) -> Option<Keys> {
        let secret = p256::SecretKey::from_slice(&unb64(secret)?).ok()?;
        Some(Keys { secret, auth: unb64(auth)? })
    }

    pub fn secret(&self) -> String {
        b64(&self.secret.to_bytes())
    }

    pub fn public(&self) -> Vec<u8> {
        self.secret.public_key().to_encoded_point(false).as_bytes().to_vec()
    }

    pub fn decrypt(&self, body: &[u8]) -> Option<Vec<u8>> {
        let salt = body.get(..16)?;
        let size = u32::from_be_bytes(body.get(16..20)?.try_into().ok()?) as usize;
        let id_end = 21 + *body.get(20)? as usize;
        let sender = body.get(21..id_end)?;
        if size < 18 || body.len() == id_end {
            return None;
        }
        let peer = p256::PublicKey::from_sec1_bytes(sender).ok()?;
        let shared =
            p256::ecdh::diffie_hellman(self.secret.to_nonzero_scalar(), peer.as_affine());
        let info = [b"WebPush: info\0", &self.public()[..], sender].concat();
        let ikm = derive::<32>(&self.auth, shared.raw_secret_bytes(), &info)?;
        let key = derive::<16>(salt, &ikm, b"Content-Encoding: aes128gcm\0")?;
        let base = derive::<12>(salt, &ikm, b"Content-Encoding: nonce\0")?;
        let key = aead::LessSafeKey::new(aead::UnboundKey::new(&aead::AES_128_GCM, &key).ok()?);

        let mut out = Vec::new();
        let count = body[id_end..].len().div_ceil(size);
        for (i, record) in body[id_end..].chunks(size).enumerate() {
            let mut nonce = base;
            for (n, c) in nonce[4..].iter_mut().zip((i as u64).to_be_bytes()) {
                *n ^= c;
            }
            let mut data = record.to_vec();
            let nonce = aead::Nonce::assume_unique_for_key(nonce);
            let plain = key.open_in_place(nonce, aead::Aad::empty(), &mut data).ok()?;
            let end = plain.iter().rposition(|&b| b != 0)?;
            // The last record ends with 2, the others with 1.
            if plain[end] != if i + 1 == count { 2 } else { 1 } {
                return None;
            }
            out.extend_from_slice(&plain[..end]);
        }
        Some(out)
    }
}

struct Len(usize);

impl hkdf::KeyType for Len {
    fn len(&self) -> usize {
        self.0
    }
}

fn derive<const N: usize>(salt: &[u8], secret: &[u8], info: &[u8]) -> Option<[u8; N]> {
    let mut out = [0; N];
    hkdf::Salt::new(hkdf::HKDF_SHA256, salt)
        .extract(secret)
        .expand(&[info], Len(N))
        .ok()?
        .fill(&mut out)
        .ok()?;
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The example in RFC 8291, section 5.
    #[test]
    fn rfc_example() {
        let keys = Keys::load(
            "q1dXpw3UpT5VOmu_cf_v6ih07Aems3njxI-JWgLcM94",
            "BTBZMqHH6r4Tts7J_aSIgg",
        )
        .unwrap();
        assert_eq!(
            b64(&keys.public()),
            "BCVxsr7N_eNgVRqvHtD0zTZsEc6-VV-JvLexhqUzORcxaOzi6-AYWXvTBHm4bjyPjs7Vd8pZGH6SRpkNtoIAiw4"
        );
        let body = unb64(concat!(
            "DGv6ra1nlYgDCS1FRnbzlwAAEABBBP4z9KsN6nGRTbVYI_c7VJSPQTBtkgcy27ml",
            "mlMoZIIgDll6e3vCYLocInmYWAmS6TlzAC8wEqKK6PBru3jl7A_yl95bQpu6cVPT",
            "pK4Mqgkf1CXztLVBSt2Ks3oZwbuwXPXLWyouBWLVWGNWQexSgSxsj_Qulcy4a-fN"
        ))
        .unwrap();
        let plain = keys.decrypt(&body).unwrap();
        assert_eq!(plain, b"When I grow up, I want to be a watermelon");

        let mut wrong = body.clone();
        *wrong.last_mut().unwrap() ^= 1;
        assert!(keys.decrypt(&wrong).is_none());
        for n in 0..body.len() {
            assert!(keys.decrypt(&body[..n]).is_none());
        }
        assert!(Keys::new().decrypt(&body).is_none());
    }
}
