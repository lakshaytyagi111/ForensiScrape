import bcrypt
import hashlib
import binascii
import os
import numpy
# to be changed content hash and image hash and hamming distance
def generate_content_hash(content):
    """
    Generate a SHA-256 hash of content
    
    Args:
        content: The content to hash (string or bytes)
        
    Returns:
        str: Hexadecimal digest of the hash
    """
    if isinstance(content, str):
        content = content.encode('utf-8')
    
    return hashlib.sha256(content).hexdigest()


class ImageHash:
	"""
	Hash encapsulation. Can be used for dictionary keys and comparisons.
	"""

	def __init__(self, binary_array):
		# type: (NDArray) -> None
		self.hash = binary_array  # type: NDArray

	def __str__(self):
		return _binary_array_to_hex(self.hash.flatten())

	def __repr__(self):
		return repr(self.hash)

	def __sub__(self, other):
		# type: (ImageHash) -> int
		if other is None:
			raise TypeError('Other hash must not be None.')
		if self.hash.size != other.hash.size:
			raise TypeError('ImageHashes must be of the same shape.', self.hash.shape, other.hash.shape)
		return numpy.count_nonzero(self.hash.flatten() != other.hash.flatten())

	def __eq__(self, other):
		# type: (object) -> bool
		if other is None:
			return False
		return numpy.array_equal(self.hash.flatten(), other.hash.flatten())  # type: ignore

	def __ne__(self, other):
		# type: (object) -> bool
		if other is None:
			return False
		return not numpy.array_equal(self.hash.flatten(), other.hash.flatten())  # type: ignore

	def __hash__(self):
		# this returns a 8 bit integer, intentionally shortening the information
		return sum([2**(i % 8) for i, v in enumerate(self.hash.flatten()) if v])

	def __len__(self):
		# Returns the bit length of the hash
		return self.hash.size

def _binary_array_to_hex(arr):
	"""
	internal function to make a hex string out of a binary array.
	"""
	bit_string = ''.join(str(b) for b in 1 * arr.flatten())
	width = int(numpy.ceil(len(bit_string) / 4))
	return '{:0>{width}x}'.format(int(bit_string, 2), width=width)

def phash(image, hash_size=32, highfreq_factor=4):
	# type: (Image.Image, int, int) -> ImageHash
	"""
	Perceptual Hash computation.

	Implementation follows https://www.hackerfactor.com/blog/index.php?/archives/432-Looks-Like-It.html

	@image must be a PIL instance.

    I have changed the image size to 9x8.
	"""

	if hash_size < 2:
		raise ValueError('Hash size must be greater than or equal to 2')

	img_size = 9 * 8
	image = image.convert('L').resize((img_size, img_size), Image.Resampling.LANCZOS) # L is used to convert to greyscale
	pixels = numpy.asarray(image)
	dct = scipy.fftpack.dct(scipy.fftpack.dct(pixels, axis=0), axis=1)
	dctlowfreq = dct[:hash_size, :hash_size]
	med = numpy.median(dctlowfreq)
	diff = dctlowfreq > med
    
	return ImageHash(diff)

def hex_to_binary(hex_string):
    """Convert a hex string to a binary array"""
    # Convert hex to int, then to binary string, then to array of 0s and 1s
    binary = bin(int(hex_string, 16))[2:].zfill(len(hex_string) * 4)  # each hex digit is 4 binary digits
    return numpy.array([int(bit) for bit in binary])

def calculate_similarity(hash1, hash2):
    """Calculate similarity percentage between two perceptual hashes"""
    # Convert hex hashes to binary arrays
    bin1 = hex_to_binary(hash1)
    bin2 = hex_to_binary(hash2)
    
    # Make sure arrays are same length
    min_len = min(len(bin1), len(bin2))
    bin1 = bin1[:min_len]
    bin2 = bin2[:min_len]
    
    # Calculate Hamming distance (number of different bits)
    hamming_distance = numpy.sum(bin1 != bin2)
    
    # Calculate similarity percentage
    max_distance = min_len  # maximum possible Hamming distance
    similarity = (1 - hamming_distance / max_distance) * 100
    
    return similarity